from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.dispatch import receiver
from organization.models import Company, Department
from .models import ChatRoom

User = get_user_model()

STAFF_ROLES = {'BUSINESS_OWNER', 'MANAGER', 'EMPLOYEE'}
MANAGER_ROLES = {'BUSINESS_OWNER', 'MANAGER'}


def ensure_company_rooms(company):
    all_staff, _ = ChatRoom.objects.get_or_create(
        company=company,
        room_type='ALL_STAFF',
        defaults={'name': 'All Staff'}
    )
    managers_hub, _ = ChatRoom.objects.get_or_create(
        company=company,
        room_type='MANAGERS',
        defaults={'name': 'Managers Hub'}
    )
    return all_staff, managers_hub


def ensure_department_room(department):
    if not department or not department.company:
        return None
    room, _ = ChatRoom.objects.get_or_create(
        company=department.company,
        department=department,
        room_type='DEPARTMENT',
        defaults={'name': f"{department.name} Team"}
    )
    if room.name != f"{department.name} Team":
        room.name = f"{department.name} Team"
        room.save(update_fields=['name'])
    return room


def sync_user_chat_rooms(user):
    if not user.company:
        return

    all_staff, managers_hub = ensure_company_rooms(user.company)

    if user.is_active and user.role in STAFF_ROLES:
        all_staff.participants.add(user)
    else:
        all_staff.participants.remove(user)

    if user.is_active and user.role in MANAGER_ROLES:
        managers_hub.participants.add(user)
    else:
        managers_hub.participants.remove(user)

    for dept_room in ChatRoom.objects.filter(company=user.company, room_type='DEPARTMENT'):
        dept = dept_room.department
        should_be_in_dept = bool(
            user.is_active
            and dept
            and dept.is_active
            and (
                user.department_id == dept.id
                or dept.manager_id == user.id
            )
        )
        if should_be_in_dept:
            dept_room.participants.add(user)
        else:
            dept_room.participants.remove(user)


@receiver(post_save, sender=Company)
def create_default_company_rooms(sender, instance, created, **kwargs):
    if created:
        ensure_company_rooms(instance)


@receiver(post_save, sender=Department)
def sync_department_room(sender, instance, **kwargs):
    room = ensure_department_room(instance)
    if room and instance.company:
        for member in User.objects.filter(company=instance.company, is_active=True):
            sync_user_chat_rooms(member)


@receiver(post_save, sender=User)
def auto_sync_staff_to_rooms(sender, instance, **kwargs):
    sync_user_chat_rooms(instance)