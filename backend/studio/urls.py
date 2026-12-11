from django.urls import path
from studio import views

urlpatterns = [
    path("health/", views.health),
    path("bootstrap/", views.bootstrap),
    path("assets/", views.assets),
    path("assets/<uuid:asset_id>/", views.asset_detail),
    path("assets/<uuid:asset_id>/retry-ark-asset/", views.retry_ark_asset),
    path("assets/<uuid:asset_id>/delete/", views.delete_asset),
    path("requirements/analyze/", views.analyze_requirement),
    path("work-orders/", views.work_orders),
    path("generation-jobs/", views.generation_jobs),
    path("generation-jobs/<uuid:job_id>/", views.generation_job_detail),
    path("outputs/<uuid:output_id>/review/", views.review_output),
    path("cases/", views.cases),
    path("requests/<path:request_id>/", views.request_lookup),
    path("prompts/optimize/", views.optimize_prompt),
]
