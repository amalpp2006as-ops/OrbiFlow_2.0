import json
from django.db import transaction
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST
from organization.models import Department
from .models import ChatRoom, Message, RoomKeyEnvelope, UserPublicKey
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

            managers_qs = User.objects.filter(id__in=manager_ids, is_active=True)
            allowed_dm_users = (same_dept_employees | managers_qs).distinct()

    allowed_dm_users = allowed_dm_users.order_by('role', 'first_name', 'username')
    group_rooms = _attach_room_display_names(group_rooms, user)

    return render(request, 'chat/dashboard.html', {
        'group_rooms': group_rooms,
        'staff_members': allowed_dm_users,
        'current_user': user,
    })

@login_required
def get_or_create_dm(request, user_id):
    user = request.user
    target = get_object_or_404(User, id=user_id, company=user.company, is_active=True)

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
            dept and target.role == 'EMPLOYEE' and target.department_id == dept.id
        )
        is_dept_manager = bool(
            dept and target.role == 'MANAGER' and (
                target.department_id == dept.id or dept.manager_id == target.id
            )
        )
        if not (is_teammate or is_dept_manager):
            return JsonResponse(
                {'error': 'You can only message your department teammates and manager.'},
                status=403
            )
    elif user.role != 'BUSINESS_OWNER':
        return JsonResponse({'error': 'Direct messaging is restricted.'}, status=403)

    room = (
        ChatRoom.objects.filter(company=user.company, room_type='DIRECT', participants=user)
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
    room = get_object_or_404(ChatRoom, id=room_id, participants=request.user)
    messages = room.messages.select_related('sender').all()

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
            'created_at': m.created_at.strftime('%I:%M %p'),
        }
        for m in messages
    ]
    display_name = (
        f"{request.user.company.name} General"
        if room.room_type == 'ALL_STAFF' and request.user.role in {'MANAGER', 'EMPLOYEE'}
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
def upload_media(request, room_id):
    room = get_object_or_404(ChatRoom, id=room_id, participants=request.user)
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
    body = json.loads(request.body)
    jwk = body.get('public_key_jwk')
    if not jwk:
        return JsonResponse({'error': 'Missing key'}, status=400)

    UserPublicKey.objects.update_or_create(
        user=request.user,
        defaults={'public_key_jwk': jwk},
    )
    return JsonResponse({'status': 'ok'})


@login_required
def room_keys(request, room_id):
    room = get_object_or_404(
        ChatRoom,
        id=room_id,
        participants=request.user
    )

    if request.method == 'POST':
        try:
            body = json.loads(request.body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse(
                {'error': 'Invalid JSON request.'},
                status=400
            )

        if not isinstance(body, dict):
            return JsonResponse(
                {'error': 'Invalid request format.'},
                status=400
            )

        envelopes = body.get('envelopes', [])

        if not isinstance(envelopes, list):
            return JsonResponse(
                {'error': 'Envelopes must be a list.'},
                status=400
            )

        participant_ids = {
            str(user_id)
            for user_id in room.participants.values_list('pk', flat=True)
        }

        validated_envelopes = []

        # Validate the complete batch before saving anything.
        for item in envelopes:
            if not isinstance(item, dict):
                return JsonResponse(
                    {'error': 'Invalid envelope data.'},
                    status=400
                )

            target_id = item.get('user_id')
            encrypted_key = item.get('encrypted_room_key')

            if target_id is None or not isinstance(encrypted_key, str) or not encrypted_key.strip():
                return JsonResponse(
                    {'error': 'Missing or invalid envelope fields.'},
                    status=400
                )

            if str(target_id) not in participant_ids:
                return JsonResponse(
                    {'error': 'Recipient is not a participant in this room.'},
                    status=403
                )

            validated_envelopes.append({
                'user_id': target_id,
                'encrypted_room_key': encrypted_key,
            })

        # Save only after every envelope has passed validation.
        with transaction.atomic():
            for item in validated_envelopes:
                RoomKeyEnvelope.objects.update_or_create(
                    room=room,
                    user_id=item['user_id'],
                    defaults={
                        'encrypted_room_key': item['encrypted_room_key']
                    },
                )

        return JsonResponse({'status': 'ok'})

    if request.method == 'GET':
        participant_keys = list(
            UserPublicKey.objects.filter(
                user__in=room.participants.all()
            ).values('user_id', 'public_key_jwk')
        )

        my_envelope = RoomKeyEnvelope.objects.filter(
            room=room,
            user=request.user
        ).first()

        return JsonResponse({
            'participant_keys': participant_keys,
            'my_encrypted_room_key': (
                my_envelope.encrypted_room_key if my_envelope else None
            ),
        })

    return JsonResponse(
        {'error': 'Method not allowed.'},
        status=405
    )