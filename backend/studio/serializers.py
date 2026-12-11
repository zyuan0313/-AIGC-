from rest_framework import serializers
from .models import WorkOrder, MediaAsset, GenerationJob, GenerationOutput, ApiCallLog
from .services.storage import media_access_url


class MediaAssetSerializer(serializers.ModelSerializer):
    public_url = serializers.SerializerMethodField()

    def get_public_url(self, obj):
        if obj.storage_backend == "tos":
            return media_access_url(obj.storage_key)
        return obj.public_url

    class Meta:
        model = MediaAsset
        fields = ["id", "original_name", "kind", "content_type", "size_bytes", "storage_backend", "public_url", "metadata", "uses_ark_asset_library", "ark_asset_id", "ark_asset_group_id", "ark_asset_status", "ark_asset_error", "created_at"]


class GenerationOutputSerializer(serializers.ModelSerializer):
    job_id = serializers.UUIDField(read_only=True, allow_null=True)
    media_url = serializers.SerializerMethodField()
    request_id = serializers.CharField(source="upstream_request_id", read_only=True)
    task_id = serializers.CharField(source="provider_task_id", read_only=True)
    asset = MediaAssetSerializer(read_only=True)

    def get_media_url(self, obj):
        if obj.asset and obj.asset.storage_backend == "tos":
            return media_access_url(obj.asset.storage_key)
        return obj.media_url

    class Meta:
        model = GenerationOutput
        fields = ["id", "job_id", "asset", "index", "media_url", "media_type", "display_prompt", "model_prompt", "parameters", "request_id", "task_id", "review_status", "review_note", "reviewed_at", "created_at"]


class GenerationJobSerializer(serializers.ModelSerializer):
    outputs = GenerationOutputSerializer(many=True, read_only=True)
    request_id = serializers.CharField(source="upstream_request_id", read_only=True)
    task_id = serializers.CharField(source="provider_task_id", read_only=True)

    class Meta:
        model = GenerationJob
        fields = ["id", "work_order_id", "kind", "video_mode", "status", "display_prompt", "model_prompt", "parameters", "request_body", "result_text", "result_data", "provider_model", "request_id", "response_id", "task_id", "response_headers", "response_text", "error_message", "started_at", "finished_at", "elapsed_ms", "created_at", "outputs"]


class WorkOrderSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkOrder
        fields = ["id", "title", "kind", "has_references", "customer_brief", "status", "created_at", "updated_at"]


class ApiCallLogSerializer(serializers.ModelSerializer):
    request_id = serializers.CharField(source="upstream_request_id", read_only=True)

    class Meta:
        model = ApiCallLog
        fields = ["id", "parent_task_id", "request_id", "endpoint", "method", "request_body", "response_status", "response_headers", "response_text", "error_message", "started_at", "finished_at", "elapsed_ms"]
