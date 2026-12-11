import logging
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from studio.models import ApiCallLog, GenerationJob, GenerationOutput, MediaAsset
from studio.services.storage import tos_client, tos_configured
from studio.services.ark_assets import delete_provider_asset

logger = logging.getLogger(__name__)


def _iter_objects(client, prefix):
    token = None
    while True:
        page = client.list_objects_type2(
            bucket=settings.TOS_BUCKET,
            prefix=prefix,
            continuation_token=token,
            max_keys=1000,
        )
        yield from page.contents
        if not page.is_truncated:
            break
        token = page.next_continuation_token
        if not token:
            raise RuntimeError("TOS listing was truncated without a continuation token.")


class Command(BaseCommand):
    help = "Delete TOS media after 7 days and database request/task logs after 15 days."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show the cleanup scope without deleting anything.")

    def handle(self, *args, **options):
        now = timezone.now()
        media_cutoff = now - timedelta(days=7)
        log_cutoff = now - timedelta(days=15)
        dry_run = options["dry_run"]

        jobs = GenerationJob.objects.filter(created_at__lte=log_cutoff)
        pending_outputs = GenerationOutput.objects.filter(job__in=jobs, review_status=GenerationOutput.Review.PENDING)
        calls = ApiCallLog.objects.filter(created_at__lte=log_cutoff)
        result = {
            "jobs": jobs.count(),
            "pending_outputs": pending_outputs.count(),
            "api_logs": calls.count(),
            "media_assets": 0,
            "tos_objects": 0,
            "tos_failures": 0,
            "ark_asset_delete_failures": 0,
            "tos_skipped": not tos_configured(),
        }

        if not dry_run:
            result["ark_asset_delete_failures"] += self._retry_expired_ark_asset_deletes()

        if tos_configured():
            tos_result = self._cleanup_tos(media_cutoff, dry_run)
            result["ark_asset_delete_failures"] += tos_result.pop("ark_asset_delete_failures", 0)
            result.update(tos_result)

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN：没有删除任何数据。"))
        else:
            with transaction.atomic():
                # Case cards are retained as a separate archive. Unreviewed outputs
                # are transient task data and are removed with their expired jobs.
                pending_outputs.delete()
                jobs.delete()  # reviewed outputs use SET_NULL and remain searchable
                calls.delete()

        details = (
            f"过期任务日志 {result['jobs']} 条，未审核输出 {result['pending_outputs']} 条，"
            f"API 调用日志 {result['api_logs']} 条；TOS 素材记录 {result['media_assets']} 条，"
            f"TOS 对象 {result['tos_objects']} 个，TOS 删除失败 {result['tos_failures']} 个，"
            f"方舟素材删除失败 {result['ark_asset_delete_failures']} 个。"
        )
        if result["tos_skipped"]:
            details += " TOS 凭据未配置，跳过 TOS 文件清理。"
        if dry_run:
            self.stdout.write(details)
        else:
            self.stdout.write(self.style.SUCCESS(details))
            logger.info("Retention cleanup complete: %s", details)
        if result["tos_failures"] or result["ark_asset_delete_failures"]:
            raise CommandError("部分 TOS 或方舟素材清理失败；记录已保留，下一次运行会重试。")

    def _retry_expired_ark_asset_deletes(self):
        failures = 0
        expired = MediaAsset.objects.filter(storage_backend="expired", ark_asset_id__gt="")
        for asset in expired.iterator(chunk_size=100):
            try:
                delete_provider_asset(asset.ark_asset_id, parent_task_id=asset.id)
                asset.ark_asset_id = ""
                asset.ark_asset_status = "deleted"
                asset.ark_asset_error = ""
                asset.save(update_fields=["ark_asset_id", "ark_asset_status", "ark_asset_error"])
                asset.delete()
            except Exception as exc:
                failures += 1
                asset.ark_asset_status = "delete_failed"
                asset.ark_asset_error = str(exc)[:4000]
                asset.save(update_fields=["ark_asset_status", "ark_asset_error"])
                logger.exception("Could not retry expired Ark asset deletion; asset_id=%s", asset.id)
        return failures

    def _cleanup_tos(self, cutoff, dry_run):
        client = tos_client()
        counts = {"media_assets": 0, "tos_objects": 0, "tos_failures": 0, "ark_asset_delete_failures": 0}
        old_assets = MediaAsset.objects.filter(storage_backend="tos", created_at__lte=cutoff)
        tracked_keys = set(old_assets.values_list("storage_key", flat=True)) if dry_run else set()

        # Delete tracked assets first. This also works if the bucket role does not
        # have ListBucket permission; the listing below additionally catches orphans.
        for asset in old_assets.iterator(chunk_size=200):
            if dry_run:
                counts["media_assets"] += 1
                continue
            try:
                if asset.ark_asset_id:
                    try:
                        delete_provider_asset(asset.ark_asset_id, parent_task_id=asset.id)
                        asset.ark_asset_id = ""
                        asset.ark_asset_status = "deleted"
                        asset.ark_asset_error = ""
                        asset.save(update_fields=["ark_asset_id", "ark_asset_status", "ark_asset_error"])
                    except Exception as exc:
                        # The source still expires on schedule. Keep a hidden DB
                        # tombstone so the Ark deletion can be retried later.
                        client.delete_object(settings.TOS_BUCKET, asset.storage_key)
                        asset.storage_backend = "expired"
                        asset.storage_key = ""
                        asset.public_url = ""
                        asset.ark_asset_status = "delete_failed"
                        asset.ark_asset_error = str(exc)[:4000]
                        asset.save(update_fields=["storage_backend", "storage_key", "public_url", "ark_asset_status", "ark_asset_error"])
                        counts["tos_objects"] += 1
                        counts["ark_asset_delete_failures"] += 1
                        logger.exception("Ark rejected deletion of an expired asset; asset_id=%s", asset.id)
                        counts["media_assets"] += 1
                        continue
                client.delete_object(settings.TOS_BUCKET, asset.storage_key)
                asset.delete()
                counts["media_assets"] += 1
                counts["tos_objects"] += 1
            except Exception:
                counts["tos_failures"] += 1
                logger.exception("Could not delete an expired TOS media asset.")

        # List only prefixes owned by this app so unrelated objects in a shared
        # bucket are never touched. This catches an upload whose DB insert failed.
        for prefix in ("uploads/", "outputs/"):
            try:
                for item in _iter_objects(client, prefix):
                    if not item.last_modified or item.last_modified > cutoff:
                        continue
                    if dry_run:
                        if item.key in tracked_keys:
                            continue
                        counts["tos_objects"] += 1
                        continue
                    try:
                        client.delete_object(settings.TOS_BUCKET, item.key)
                        MediaAsset.objects.filter(storage_backend="tos", storage_key=item.key).delete()
                        counts["tos_objects"] += 1
                    except Exception:
                        counts["tos_failures"] += 1
                        logger.exception("Could not delete an expired TOS object under an app-owned prefix.")
            except Exception:
                counts["tos_failures"] += 1
                logger.exception("Could not list an app-owned TOS prefix during retention cleanup.")

        return counts
