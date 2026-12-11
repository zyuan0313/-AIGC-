import uuid
from django.db import models


class WorkOrder(models.Model):
    class Kind(models.TextChoices):
        IMAGE = "image", "生图"
        VIDEO = "video", "生视频"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200, blank=True)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    has_references = models.BooleanField(default=False)
    customer_brief = models.TextField()
    status = models.CharField(max_length=24, default="draft")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]


class MediaAsset(models.Model):
    class Kind(models.TextChoices):
        IMAGE = "image", "图片"
        VIDEO = "video", "视频"
        AUDIO = "audio", "音频"
        OTHER = "other", "其他"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    original_name = models.CharField(max_length=255)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    content_type = models.CharField(max_length=120, blank=True)
    size_bytes = models.PositiveBigIntegerField(default=0)
    storage_backend = models.CharField(max_length=20, default="local")
    storage_key = models.CharField(max_length=700)
    public_url = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    uses_ark_asset_library = models.BooleanField(default=False)
    ark_asset_id = models.CharField(max_length=160, blank=True, db_index=True)
    ark_asset_group_id = models.CharField(max_length=160, blank=True)
    ark_asset_status = models.CharField(max_length=24, default="none", db_index=True)
    ark_asset_error = models.TextField(blank=True)
    ark_asset_delete_requested = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class GenerationJob(models.Model):
    class Kind(models.TextChoices):
        REQUIREMENT = "requirement", "需求理解"
        IMAGE = "image", "生图"
        VIDEO = "video", "生视频"
        OPTIMIZATION = "optimization", "效果优化"

    class Status(models.TextChoices):
        QUEUED = "queued", "排队中"
        RUNNING = "running", "生成中"
        SUCCEEDED = "succeeded", "完成"
        FAILED = "failed", "失败"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    work_order = models.ForeignKey(WorkOrder, null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    video_mode = models.CharField(max_length=16, blank=True, default="")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    display_prompt = models.TextField(blank=True)
    model_prompt = models.TextField(blank=True)
    parameters = models.JSONField(default=dict, blank=True)
    request_body = models.JSONField(default=dict, blank=True)
    result_text = models.TextField(blank=True)
    result_data = models.JSONField(default=dict, blank=True)
    provider = models.CharField(max_length=40, default="ark")
    provider_model = models.CharField(max_length=160, blank=True)
    upstream_request_id = models.CharField(max_length=255, blank=True, db_index=True)
    response_id = models.CharField(max_length=255, blank=True, db_index=True)
    provider_task_id = models.CharField(max_length=255, blank=True, db_index=True)
    response_headers = models.JSONField(default=dict, blank=True)
    response_text = models.TextField(blank=True)
    error_message = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    elapsed_ms = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class GenerationOutput(models.Model):
    class Review(models.TextChoices):
        PENDING = "pending", "待审核"
        QUALIFIED = "qualified", "合格"
        UNQUALIFIED = "unqualified", "不合格"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.ForeignKey(GenerationJob, null=True, blank=True, on_delete=models.SET_NULL, related_name="outputs")
    asset = models.ForeignKey(MediaAsset, null=True, blank=True, on_delete=models.SET_NULL, related_name="outputs")
    index = models.PositiveSmallIntegerField(default=1)
    media_url = models.TextField(blank=True)
    media_type = models.CharField(max_length=12, default="image")
    display_prompt = models.TextField(blank=True)
    model_prompt = models.TextField(blank=True)
    parameters = models.JSONField(default=dict, blank=True)
    upstream_request_id = models.CharField(max_length=255, blank=True, db_index=True)
    provider_task_id = models.CharField(max_length=255, blank=True)
    review_status = models.CharField(max_length=16, choices=Review.choices, default=Review.PENDING, db_index=True)
    review_note = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["index", "created_at"]
        constraints = [models.UniqueConstraint(fields=["job", "index"], name="unique_output_per_job_index")]


class ApiCallLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    parent_task_id = models.UUIDField(null=True, blank=True, db_index=True)
    upstream_request_id = models.CharField(max_length=255, blank=True, db_index=True)
    endpoint = models.CharField(max_length=300)
    method = models.CharField(max_length=12, default="POST")
    request_body = models.JSONField(default=dict, blank=True)
    response_status = models.PositiveSmallIntegerField(null=True, blank=True)
    response_headers = models.JSONField(default=dict, blank=True)
    response_text = models.TextField(blank=True)
    error_message = models.TextField(blank=True)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    elapsed_ms = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class ArkAssetLibraryConfig(models.Model):
    """Singleton row for the app-owned AIGC asset group and global CreateAsset throttle."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    project_name = models.CharField(max_length=128, default="default")
    group_id = models.CharField(max_length=160, blank=True)
    create_call_times = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class GenerationAssetUsage(models.Model):
    job = models.ForeignKey(GenerationJob, on_delete=models.CASCADE, related_name="asset_usages")
    asset = models.ForeignKey(MediaAsset, null=True, blank=True, on_delete=models.SET_NULL, related_name="generation_usages")
    released_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["job", "asset"], name="unique_generation_asset_usage")]
