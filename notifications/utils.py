
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


def send_notification_to_user(notification):
    """
    Send a saved notification to the recipient through WebSockets.
    The database notification remains available after refresh or login.
    """

    channel_layer = get_channel_layer()

    if channel_layer is None:
        return

    notification_data = {
        'id': notification.id,
        'title': notification.title,
        'message': notification.message,
        'priority': notification.priority,
        'type': notification.notification_type,
        'link': notification.link,
        'is_read': notification.is_read,
        'created_at': notification.created_at.isoformat(),
    }

    async_to_sync(channel_layer.group_send)(
        f'notifications_user_{notification.recipient_id}',
        {
            'type': 'notification.message',
            'notification': notification_data,
        }
    )
