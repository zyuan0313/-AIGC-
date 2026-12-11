from celery import shared_task
from .services.workflows import execute_generation_job


@shared_task(name="studio.execute_generation_job")
def execute_generation_job_task(job_id):
    execute_generation_job(job_id)


@shared_task(name="studio.create_ark_asset")
def create_ark_asset_task(asset_id):
    from .services.ark_assets import create_ark_asset
    create_ark_asset(asset_id)
