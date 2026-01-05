from django.urls import path
from .views import (
    FileUploadAPIView, TaskStatusAPIView,
    LoginAPIView, MeAPIView, UserFeaturesAPIView,
    UploadedFileListAPIView, DatabaseRecordsAPIView, UserManagementAPIView,
    UserPermissionsAPIView, WebhookAPIView, StartProcessingWebhookAPIView,
    StoreMetadataAPIView, PromoteToMainWebhookAPIView, StoreFileDetailsAPIView,
    TriggerProcessingWebhookAPIView, FetchTempDataAPIView, APIEndpointsAPIView,
    ConfirmUploadAPIView, ProcessWebhookAPIView
)

urlpatterns = [
    path("login/", LoginAPIView.as_view(), name="login"),
    path("upload/", FileUploadAPIView.as_view(), name="file-upload"),
    path("task-status/<str:task_id>/", TaskStatusAPIView.as_view(), name="task-status"),
    path("me/", MeAPIView.as_view(), name="me"),
    path("my-features/", UserFeaturesAPIView.as_view(), name="my-features"),
    path("uploaded-files/", UploadedFileListAPIView.as_view(), name="uploaded-files"),
    path("database-records/", DatabaseRecordsAPIView.as_view(), name="database-records"),
    path("user-management/", UserManagementAPIView.as_view(), name="user-management"),
    path("user-permissions/", UserPermissionsAPIView.as_view(), name="user-permissions"),
    path("webhook/", WebhookAPIView.as_view(), name="webhook"),
    path("webhook/start-processing/", StartProcessingWebhookAPIView.as_view(), name="start-processing"),
    path("store-metadata/", StoreMetadataAPIView.as_view(), name="store-metadata"),
    path("webhook/promote-to-main/", PromoteToMainWebhookAPIView.as_view(), name="promote-to-main"),
    path("webhook/trigger-processing/", TriggerProcessingWebhookAPIView.as_view(), name="trigger-processing"),
    path("webhook/<str:file_id>/", WebhookAPIView.as_view(), name="webhook-detail"),
    path("store-file-details/", StoreFileDetailsAPIView.as_view(), name="store-file-details"),
    path("fetch-temp-data/", FetchTempDataAPIView.as_view(), name="fetch-temp-data"),
    path("confirm-upload/<str:file_id>/", ConfirmUploadAPIView.as_view(), name="confirm-upload"),
    path("webhook/process/", ProcessWebhookAPIView.as_view(), name="process-webhook"),
    path("api-endpoints/", APIEndpointsAPIView.as_view(), name="api-endpoints"),
]
