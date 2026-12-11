from django.contrib import admin
from .models import ApiCallLog, GenerationJob, GenerationOutput, MediaAsset, WorkOrder


@admin.register(WorkOrder)
class WorkOrderAdmin(admin.ModelAdmin):
    list_display = ("id", "kind", "status", "created_at")
    search_fields = ("title", "customer_brief")


@admin.register(GenerationJob)
class GenerationJobAdmin(admin.ModelAdmin):
    list_display = ("id", "kind", "status", "provider_model", "upstream_request_id", "created_at")
    search_fields = ("upstream_request_id", "provider_task_id", "display_prompt")
    readonly_fields = ("request_body", "response_headers", "response_text")


@admin.register(GenerationOutput)
class GenerationOutputAdmin(admin.ModelAdmin):
    list_display = ("id", "job", "media_type", "review_status", "upstream_request_id", "created_at")
    list_filter = ("review_status", "media_type")


@admin.register(MediaAsset)
class MediaAssetAdmin(admin.ModelAdmin):
    list_display = ("id", "original_name", "kind", "storage_backend", "size_bytes", "created_at")
    search_fields = ("original_name",)


@admin.register(ApiCallLog)
class ApiCallLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "endpoint", "response_status", "upstream_request_id", "elapsed_ms")
    search_fields = ("upstream_request_id", "endpoint")
    readonly_fields = ("request_body", "response_headers", "response_text")
