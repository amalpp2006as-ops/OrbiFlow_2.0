from django.urls import path
from . import views

urlpatterns = [
    path('', views.chat_dashboard, name='chat-dashboard'),

    path('dm/<int:user_id>/', views.get_or_create_dm, name='chat-dm'),

    path('room/<uuid:room_id>/messages/', views.room_messages, name='chat-messages'),

    path('room/<uuid:room_id>/upload/', views.upload_media, name='chat-upload'),

    path('keys/public/', views.save_public_key, name='chat-save-public-key'),

    path('room/<uuid:room_id>/keys/', views.room_keys, name='chat-room-keys'),

    # Message deletion
    path(
        'room/<uuid:room_id>/message/<int:message_id>/delete/',
        views.delete_message,
        name='chat-delete-message'
    ),

    # Clear conversation for the current user
    path(
        'room/<uuid:room_id>/delete-all/',
        views.delete_all_messages,
        name='chat-delete-all'
    ),
]