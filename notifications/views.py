from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST
from django.shortcuts import get_object_or_404

from .models import Notification


@login_required
@require_GET
def notification_feed(request):

    notifications = Notification.objects.filter(
        recipient=request.user
    ).order_by('-created_at')[:20]

    unread = Notification.objects.filter(
        recipient=request.user,
        is_read=False
    )

    data = []

    for item in notifications:
        data.append({
            'id': item.id,
            'title': item.title,
            'message': item.message,
            'priority': item.priority,
            'type': item.notification_type,
            'link': item.link,
            'is_read': item.is_read,
            'created_at': item.created_at.isoformat(),
        })

    return JsonResponse({
        'notifications': data,
        'counts': {
            'urgent': unread.filter(priority='URGENT').count(),
            'important': unread.filter(priority='IMPORTANT').count(),
            'general': unread.filter(priority='GENERAL').count(),
            'total': unread.count(),
        }
    })


@login_required
@require_POST
def mark_notification_read(request, notification_id):

    notification = get_object_or_404(
        Notification,
        id=notification_id,
        recipient=request.user
    )

    notification.is_read = True
    notification.save(update_fields=['is_read'])

    return JsonResponse({
        'success': True,
        'message': 'Notification marked as read.'
    })


@login_required
@require_POST
def delete_notification(request, notification_id):

    notification = get_object_or_404(
        Notification,
        id=notification_id,
        recipient=request.user
    )

    notification.delete()

    return JsonResponse({
        'success': True,
        'message': 'Notification deleted.'
    })


@login_required
@require_POST
def delete_all_notifications(request):

    deleted_count, _ = Notification.objects.filter(
        recipient=request.user
    ).delete()

    return JsonResponse({
        'success': True,
        'deleted_count': deleted_count,
        'message': 'All notifications deleted.'
    })


@login_required
@require_POST
def send_broadcast_notification(request):
    if request.user.role != 'BUSINESS_OWNER':
        return JsonResponse({'success': False, 'message': 'Permission denied.'}, status=403)

    company = request.user.company
    if not company:
        return JsonResponse({'success': False, 'message': 'Company not found.'}, status=400)

    title = request.POST.get('title', '').strip()
    message = request.POST.get('message', '').strip()
    priority = request.POST.get('priority', 'GENERAL')

    if not title or not message:
        return JsonResponse({'success': False, 'message': 'Title and message are required.'}, status=400)

    if priority not in ['URGENT', 'IMPORTANT', 'GENERAL']:
        return JsonResponse({'success': False, 'message': 'Invalid priority.'}, status=400)

    from accounts.models import User

    recipients = User.objects.filter(
        company=company,
        role__in=['MANAGER', 'EMPLOYEE'],
        is_active=True
    )

    recipient_ids = list(recipients.values_list('id', flat=True))
    recipient_ids.append(request.user.id)

    Notification.objects.bulk_create([
        Notification(
            company=company,
            recipient_id=user_id,
            sender=request.user,
            title=title,
            message=message,
            priority=priority,
            notification_type='ANNOUNCEMENT',
            is_broadcast=True
        )
        for user_id in set(recipient_ids)
    ])

    return JsonResponse({
        'success': True,
        'message': 'Notification sent successfully.'
    })
