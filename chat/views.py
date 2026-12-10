import json

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.db import transaction
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from organization.models import Department
from django.utils import timezone

from .models import (
    ChatRoom,
    Message,
    MessageDeletion,
    RoomKeyEnvelope,
    UserPublicKey,
)

from .signals import STAFF_ROLES, ensure_department_room, sync_user_chat_rooms


User = get_user_model()


def _get_manager_department(user):
    return user.department or Department.objects.filter(
        manager=user,
        company=user.company,
        is_active=True
    ).first()


def _attach_room_display_names(rooms, user):
    room_list = list(rooms)

    for room in room_list:
        if room.room_type == 'ALL_STAFF' and user.role in {'MANAGER', 'EMPLOYEE'}:
            room.display_name = f"{user.company.name} Company Hub"
        else:
            room.display_name = room.name

    return room_list


def _broadcast_message_deletion(room_id, message_id):
    channel_layer = get_channel_layer()

    if channel_layer:
        async_to_sync(channel_layer.group_send)(
            f'chat_{room_id}',
            {
                'type': 'message_deleted',
                'message_id': message_id,
            }
        )


@login_required
def chat_dashboard(request):
    user = request.user

    if not user.company:
        return render(request, 'chat/dashboard.html', {'no_company': True})

    sync_user_chat_rooms(user)

    group_rooms = ChatRoom.objects.none()
    allowed_dm_users = User.objects.none()

    if user.role == 'BUSINESS_OWNER':
        group_rooms = ChatRoom.objects.filter(
            company=user.company,
            room_type__in=['ALL_STAFF', 'MANAGERS'],
            participants=user,
        ).order_by('room_type', 'name')

        allowed_dm_users = User.objects.filter(
            company=user.company,
            role__in=STAFF_ROLES,
            is_active=True,
        ).exclude(id=user.id)

    elif user.role == 'MANAGER':
        dept = _get_manager_department(user)

        if dept:
            ensure_department_room(dept)
            sync_user_chat_rooms(user)

        group_rooms = ChatRoom.objects.filter(
            company=user.company,
            room_type__in=['ALL_STAFF', 'MANAGERS', 'DEPARTMENT'],
            participants=user,
        ).order_by('room_type', 'name')

        if dept:
            allowed_dm_users = User.objects.filter(
                company=user.company,
                department=dept,
                role='EMPLOYEE',
                is_active=True,
            ).exclude(id=user.id)

    elif user.role == 'EMPLOYEE':
        dept = user.department

        if dept:
            ensure_department_room(dept)
            sync_user_chat_rooms(user)

        group_rooms = ChatRoom.objects.filter(
            company=user.company,
            room_type__in=['ALL_STAFF', 'DEPARTMENT'],
            participants=user,
        ).order_by('room_type', 'name')

        if dept:
            manager_ids = set()

            if dept.manager_id:
                manager_ids.add(dept.manager_id)

            manager_ids.update(
                User.objects.filter(
                    company=user.company,
                    department=dept,
                    role='MANAGER',
                    is_active=True
                ).values_list('id', flat=True)
            )

            same_dept_employees = User.objects.filter(
                company=user.company,
                department=dept,
                role='EMPLOYEE',
                is_active=True
            ).exclude(id=user.id)

            managers_qs = User.objects.filter(
                id__in=manager_ids,
                is_active=True
            )

            allowed_dm_users = (
                same_dept_employees | managers_qs
            ).distinct()

    allowed_dm_users = allowed_dm_users.order_by(
        'role', 'first_name', 'username'
    )

    group_rooms = _attach_room_display_names(group_rooms, user)

    return render(request, 'chat/dashboard.html', {
        'group_rooms': group_rooms,
        'staff_members': allowed_dm_users,
        'current_user': user,
    })


@login_required
def get_or_create_dm(request, user_id):
    user = request.user

    target = get_object_or_404(
        User,
        id=user_id,
        company=user.company,
        is_active=True
    )

    if user.role == 'MANAGER':
        dept = _get_manager_department(user)

        if not dept or target.role != 'EMPLOYEE' or target.department_id != dept.id:
            return JsonResponse(
                {'error': 'You can only message employees in your department.'},
                status=403
            )

    elif user.role == 'EMPLOYEE':
        dept = user.department

        is_teammate = bool(
            dept and target.role == 'EMPLOYEE'
            and target.department_id == dept.id
        )

        is_dept_manager = bool(
            dept and target.role == 'MANAGER' and (
                target.department_id == dept.id
                or dept.manager_id == target.id
            )
        )

        if not (is_teammate or is_dept_manager):
            return JsonResponse(
                {'error': 'You can only message your department teammates and manager.'},
                status=403
            )

    elif user.role != 'BUSINESS_OWNER':
        return JsonResponse(
            {'error': 'Direct messaging is restricted.'},
            status=403
        )

    room = (
        ChatRoom.objects.filter(
            company=user.company,
            room_type='DIRECT',
            participants=user
        )
        .filter(participants=target)
        .first()
    )

    if not room:
        room = ChatRoom.objects.create(
            company=user.company,
            name=f"{user.username} & {target.username}",
            room_type='DIRECT',
        )

        room.participants.add(user, target)

    return JsonResponse({
        'room_id': str(room.id),
        'name': target.get_full_name() or target.username,
        'role': target.get_role_display(),
        'room_type': 'DIRECT',
        'target_user_id': target.id,
    })


@login_required
def room_messages(request, room_id):
    room = get_object_or_404(
        ChatRoom,
        id=room_id,
        participants=request.user
    )

    hidden_message_ids = MessageDeletion.objects.filter(
        user=request.user,
        message__room=room
    ).values_list('message_id', flat=True)

    messages = (
        room.messages
        .exclude(id__in=hidden_message_ids)
        .select_related('sender')
        .all()
    )

    data = [
        {
            'id': m.id,
            'sender_id': m.sender_id,
            'sender_name': m.sender.get_full_name() or m.sender.username,
            'sender_role': m.sender.role,
            'ciphertext': m.ciphertext,
            'iv': m.iv,
            'message_type': m.message_type,
            'attachment_url': m.attachment.url if m.attachment else '',
            'created_at': timezone.localtime(m.created_at).strftime('%I:%M %p'),
            'created_at_iso': timezone.localtime(m.created_at).isoformat(),
        }
        for m in messages
    ]

    display_name = (
        f"{request.user.company.name} General"
        if room.room_type == 'ALL_STAFF'
        and request.user.role in {'MANAGER', 'EMPLOYEE'}
        else room.name
    )

    return JsonResponse({
        'room_id': str(room.id),
        'room_name': display_name,
        'room_type': room.room_type,
        'member_count': room.participants.count(),
        'messages': data,
    })

@login_required
@require_POST
def delete_message(request, room_id, message_id):
    room = get_object_or_404(
        ChatRoom,
        id=room_id,
        participants=request.user
    )

    message = get_object_or_404(
        Message,
        id=message_id,
        room=room
    )

    try:
        body = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid request.'}, status=400)

    delete_type = body.get('delete_type')

    if delete_type == 'me':
        MessageDeletion.objects.get_or_create(
            message=message,
            user=request.user
        )

        return JsonResponse({
            'status': 'success',
            'message': 'Message deleted for you.'
        })

    if delete_type == 'everyone':
        if message.sender_id != request.user.id:
            return JsonResponse({
                'error': 'You can only delete your own messages for everyone.'
            }, status=403)

        message_id_value = message.id
        attachment_name = message.attachment.name if message.attachment else ''

        message.delete()

        if attachment_name:
            from django.core.files.storage import default_storage
            if default_storage.exists(attachment_name):
                default_storage.delete(attachment_name)

        _broadcast_message_deletion(room.id, message_id_value)

        return JsonResponse({
            'status': 'success',
            'message': 'Message deleted for everyone.'
        })

    return JsonResponse({
        'error': 'Invalid deletion option.'
    }, status=400)


@login_required
@require_POST
def delete_all_messages(request, room_id):
    room = get_object_or_404(
        ChatRoom,
        id=room_id,
        participants=request.user
    )

    message_ids = list(
        room.messages.values_list('id', flat=True)
    )

    existing_deletions = set(
        MessageDeletion.objects.filter(
            user=request.user,
            message_id__in=message_ids
        ).values_list('message_id', flat=True)
    )

    MessageDeletion.objects.bulk_create(
        [
            MessageDeletion(
                message_id=message_id,
                user=request.user
            )
            for message_id in message_ids
            if message_id not in existing_deletions
        ],
        ignore_conflicts=True
    )

    return JsonResponse({
        'status': 'success',
        'message': 'Conversation cleared for you.'
    })


@login_required
@require_POST
def upload_media(request, room_id):
    room = get_object_or_404(
        ChatRoom,
        id=room_id,
        participants=request.user
    )

    file_obj = request.FILES.get('file')
    message_type = request.POST.get('message_type', 'image')
    ciphertext = request.POST.get('ciphertext', '')
    iv = request.POST.get('iv', '')

    if not file_obj:
        return JsonResponse({'error': 'No file provided'}, status=400)

    msg = Message.objects.create(
        room=room,
        sender=request.user,
        ciphertext=ciphertext,
        iv=iv,
        message_type=message_type,
        attachment=file_obj,
    )

    return JsonResponse({
        'id': msg.id,
        'sender_id': msg.sender_id,
        'sender_name': msg.sender.get_full_name() or msg.sender.username,
        'sender_role': msg.sender.role,
        'ciphertext': msg.ciphertext,
        'iv': msg.iv,
        'message_type': msg.message_type,
        'attachment_url': msg.attachment.url if msg.attachment else '',
        'created_at': msg.created_at.strftime('%I:%M %p'),
    })


@login_required
@require_POST
def save_public_key(request):
    try:
        body = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid request.'}, status=400)

    jwk = body.get('public_key_jwk')

    if not jwk:
        return JsonResponse({'error': 'Missing key'}, status=400)

    existing_key = UserPublicKey.objects.filter(
        user=request.user
    ).first()

    if existing_key:
        if existing_key.public_key_jwk != jwk:
            return JsonResponse(
                {
                    'error': (
                        'A different encryption public key is already registered '
                        'for this account. The existing key was not replaced. '
                        'Use the account key-recovery process before changing devices '
                        'or browser storage.'
                    )
                },
                status=409
            )

        return JsonResponse({'status': 'ok', 'status_detail': 'already_registered'})

    UserPublicKey.objects.create(
        user=request.user,
        public_key_jwk=jwk
    )

    return JsonResponse({'status': 'ok', 'status_detail': 'created'})


@login_required
def room_keys(request, room_id):
    room = get_object_or_404(
        ChatRoom,
        id=room_id,
        participants=request.user
    )

    if request.method == 'POST':
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Authentication required.'}, status=401)

        try:
            body = json.loads(request.body or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'error': 'Invalid request.'}, status=400)

        envelopes = body.get('envelopes')

        if not isinstance(envelopes, list) or not envelopes:
            return JsonResponse(
                {'error': 'No room-key envelopes were provided.'},
                status=400
            )

        participant_ids = set(
            str(user_id)
            for user_id in room.participants.values_list('id', flat=True)
        )

        submitted_ids = []
        cleaned_envelopes = []

        for item in envelopes:
            if not isinstance(item, dict):
                return JsonResponse(
                    {'error': 'Invalid room-key envelope.'},
                    status=400
                )

            target_id = item.get('user_id')
            encrypted_key = item.get('encrypted_room_key')

            if not target_id or not isinstance(encrypted_key, str) or not encrypted_key:
                return JsonResponse(
                    {'error': 'Every participant must have a valid encrypted room key.'},
                    status=400
                )

            target_id = str(target_id)

            if target_id not in participant_ids:
                return JsonResponse(
                    {'error': 'A room-key envelope targets a non-participant.'},
                    status=400
                )

            if target_id in submitted_ids:
                return JsonResponse(
                    {'error': 'Duplicate room-key envelope.'},
                    status=400
                )

            submitted_ids.append(target_id)
            cleaned_envelopes.append((target_id, encrypted_key))

        if set(submitted_ids) != participant_ids:
            return JsonResponse(
                {
                    'error': (
                        'A room key must be encrypted for every participant. '
                        'No room keys were saved.'
                    )
                },
                status=400
            )

        try:
            with transaction.atomic():

                existing_envelopes = {
                    str(envelope.user_id): envelope.encrypted_room_key
                    for envelope in RoomKeyEnvelope.objects.select_for_update().filter(
                        room=room
                    )
                }

                for target_id, encrypted_key in cleaned_envelopes:
                    existing_value = existing_envelopes.get(target_id)

                    if existing_value and existing_value != encrypted_key:
                        return JsonResponse(
                            {
                                'error': (
                                    'This conversation already has an encryption key. '
                                    'Existing room keys cannot be overwritten.'
                                )
                            },
                            status=409
                        )

                for target_id, encrypted_key in cleaned_envelopes:
                    envelope, created = RoomKeyEnvelope.objects.get_or_create(
                        room=room,
                        user_id=target_id,
                        defaults={
                            'encrypted_room_key': encrypted_key
                        }
                    )

                    if not created and envelope.encrypted_room_key != encrypted_key:
                        return JsonResponse(
                            {
                                'error': (
                                    'Another participant initialized this conversation '
                                    'with a different key. Existing room keys were not changed.'
                                )
                            },
                            status=409
                        )

        except Exception:
            return JsonResponse(
                {'error': 'Unable to save the conversation encryption keys.'},
                status=500
            )

        return JsonResponse({'status': 'ok'})

    participant_users = room.participants.all()

    participant_keys = list(
        UserPublicKey.objects.filter(
            user__in=participant_users
        ).values('user_id', 'public_key_jwk')
    )

    my_envelope = RoomKeyEnvelope.objects.filter(
        room=room,
        user=request.user
    ).first()

    return JsonResponse({
        'participant_keys': participant_keys,
        'participant_count': participant_users.count(),
        'room_envelope_count': RoomKeyEnvelope.objects.filter(
            room=room
        ).count(),
        'my_encrypted_room_key': (
            my_envelope.encrypted_room_key
            if my_envelope else None
        ),
    })
