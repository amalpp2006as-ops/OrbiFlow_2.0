from django.urls import path
from . import views

app_name = 'notifications'

urlpatterns = [
    path('feed/', views.notification_feed, name='feed'),
    path('send-broadcast/', views.send_broadcast_notification, name='send-broadcast'),
    path('delete/<int:notification_id>/', views.delete_notification, name='delete'),
    path('delete-all/', views.delete_all_notifications, name='delete-all'),
    path(
        'read/<int:notification_id>/',
        views.mark_notification_read,
        name='mark-read'
    ),
]


