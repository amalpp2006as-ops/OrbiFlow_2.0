from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from django.shortcuts import get_object_or_404
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from .models import Invitation, Department
from django.core.validators import validate_email
import secrets
from django.contrib.auth.hashers import make_password
from django.contrib.auth.hashers import check_password
import os
from django.core.files import File
from django.core.files.storage import default_storage
from django.utils.text import get_valid_filename
from django.http import JsonResponse
from django.contrib.auth import logout
from django.views.decorators.http import require_POST
from django.contrib.auth import login

from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError

from django.views.decorators.http import require_POST
from .models import Company, Department, Customer


from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.contrib import messages
from careers.models import JobVacancy, JobApplication

from django.core.paginator import Paginator
from django.conf import settings

User = get_user_model()


# MANAGERS LIST
@login_required
def managers_list(request):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    managers = User.objects.filter(
        company=request.user.company,
        role='MANAGER'
    ).order_by('-created_at')

    invitations = Invitation.objects.filter(
        company=request.user.company,
        role='MANAGER',
        is_used=False
    ).order_by('-created_at')

    return render(request, 'organization/managers/managers.html', {
        'managers': managers,
        'invitations': invitations
    })

# ADD MANAGER

@login_required
def add_manager(request):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    departments = Department.objects.filter(
        company=request.user.company,
        is_active=True
    ).order_by('name')

    if request.method == 'POST':

        email = request.POST.get('email', '').strip().lower()
        department_id = request.POST.get('department')
        designation = request.POST.get('designation', '').strip()

        if not email or not department_id or not designation:
            messages.error(request, 'Please fill in all fields.')
            return redirect('add-manager')

        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, 'Please enter a valid email address.')
            return redirect('add-manager')

        if User.objects.filter(email__iexact=email).exists():
            messages.error(request, 'An account with this email already exists.')
            return redirect('add-manager')

        department = get_object_or_404(
            Department,
            id=department_id,
            company=request.user.company,
            is_active=True
        )

        if department.manager:
            messages.error(
                request,
                'This department already has a manager.'
            )
            return redirect('add-manager')

        existing_invitation = Invitation.objects.filter(
            company=request.user.company,
            department=department,
            role='MANAGER',
            is_used=False,
            expires_at__gt=timezone.now()
        ).exists()

        if existing_invitation:
            messages.error(
                request,
                'An invitation already exists for this department.'
            )
            return redirect('add-manager')

        invitation = Invitation.objects.create(
            company=request.user.company,
            email=email,
            role='MANAGER',
            department=department,
            designation=designation,
            invited_by=request.user,
            expires_at=timezone.now() + timedelta(days=2)
        )

        invitation_link = request.build_absolute_uri(
            reverse(
                'accept-manager-invitation',
                args=[invitation.invitation_code]
            )
        )

        try:
            send_mail(
                subject='Invitation to join OrbiFlow',
                message=(
                    f'You have been invited to join '
                    f'{request.user.company.name} as a Manager.\n\n'
                    f'Department: {department.name}\n'
                    f'Designation: {designation}\n\n'
                    f'Click the link below to create your account:\n'
                    f'{invitation_link}\n\n'
                    f'This invitation expires in 2 days.'
                ),
                from_email=None,
                recipient_list=[email],
                fail_silently=False
            )

            messages.success(
                request,
                'Manager invitation sent successfully.'
            )

        except Exception:
            invitation.delete()
            messages.error(
                request,
                'Unable to send invitation email. Check your email settings.'
            )

        return redirect('managers-list')

    return render(request, 'organization/forms/add_manager.html', {
        'departments': departments
    })
# ACCEPT MANAGER INVITATION
def accept_manager_invitation(request, invitation_code):

    invitation = get_object_or_404(
        Invitation,
        invitation_code=invitation_code
    )

    if not invitation.is_valid() or not invitation.company.is_active:
        return render(request, 'organization/invitations/invitation_expired.html')

    session_key = f'manager_invitation_{invitation_code}'

    # SEND OTP
    if request.method == 'POST' and request.POST.get('action') == 'send_otp':

        otp = str(secrets.randbelow(900000) + 100000)

        try:
            send_mail(
                subject='OrbiFlow - Email Verification',
                message=(
                    f'Your OrbiFlow verification code is: {otp}\n\n'
                    'This OTP is valid for 10 minutes.\n'
                    'Do not share this code with anyone.'
                ),
                from_email=None,
                recipient_list=[invitation.email],
                fail_silently=False
            )

            request.session[session_key] = {
                'otp': make_password(otp),
                'expires_at': (
                    timezone.now() + timedelta(minutes=10)
                ).isoformat(),
                'attempts': 0,
                'verified': False
            }

            return JsonResponse({
                'success': True,
                'message': 'OTP sent successfully to your email.'
            })

        except Exception:
            return JsonResponse({
                'success': False,
                'message': 'Unable to send OTP. Please try again.'
            })

    # VERIFY OTP
    if request.method == 'POST' and request.POST.get('action') == 'verify_otp':

        registration_data = request.session.get(session_key)

        if not registration_data:
            return JsonResponse({
                'success': False,
                'message': 'Please request an OTP first.'
            })

        expiry = timezone.datetime.fromisoformat(
            registration_data['expires_at']
        )

        if timezone.now() > expiry:
            request.session.pop(session_key, None)

            return JsonResponse({
                'success': False,
                'message': 'OTP expired. Please request a new OTP.'
            })

        otp = request.POST.get('otp', '').strip()

        if registration_data.get('attempts', 0) >= 5:
            request.session.pop(session_key, None)

            return JsonResponse({
                'success': False,
                'message': 'Too many incorrect attempts. Please request a new OTP.'
            })

        if not check_password(otp, registration_data['otp']):

            registration_data['attempts'] += 1
            request.session[session_key] = registration_data

            return JsonResponse({
                'success': False,
                'message': 'Incorrect OTP. Please try again.'
            })

        registration_data['verified'] = True
        registration_data.pop('otp', None)

        request.session[session_key] = registration_data

        return JsonResponse({
            'success': True,
            'message': 'Email verified successfully.'
        })

    # CREATE MANAGER ACCOUNT
    if request.method == 'POST' and request.POST.get('action') == 'create_account':

        otp_required = getattr(settings, 'ENABLE_OTP_VERIFICATION', True)
        registration_data = request.session.get(session_key)

        if otp_required and (not registration_data or not registration_data.get('verified')):
            return JsonResponse({
                'success': False,
                'message': 'Please verify your email before creating your account.'
            })
        
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        username = request.POST.get('username', '').strip()
        phone = request.POST.get('phone', '').strip()

        address = request.POST.get('address', '').strip()
        city = request.POST.get('city', '').strip()
        state = request.POST.get('state', '').strip()
        postal_code = request.POST.get('postal_code', '').strip()

        password = request.POST.get('password', '')
        confirm_password = request.POST.get('confirm_password', '')

        profile_picture = request.FILES.get('profile_picture')

        errors = {}

        if not first_name:
            errors['first_name'] = 'Please enter your first name.'

        if not last_name:
            errors['last_name'] = 'Please enter your last name.'

        if not username:
            errors['username'] = 'Please choose a username.'
        elif len(username) < 3 or len(username) > 30 or not username.replace('_', '').isalnum():
            errors['username'] = 'Username must be 3–30 characters and contain only letters, numbers or underscores.'
        elif User.objects.filter(username__iexact=username).exists():
            errors['username'] = 'This username is already taken.'

        if not phone:
            errors['phone'] = 'Please enter your phone number.'
        elif not phone.replace('+', '').replace('-', '').replace(' ', '').isdigit() or len(phone.replace('+', '').replace('-', '').replace(' ', '')) < 7:
            errors['phone'] = 'Please enter a valid phone number.'

        if not address:
            errors['address'] = 'Please enter your address.'

        if not city:
            errors['city'] = 'Please enter your city.'

        if not state:
            errors['state'] = 'Please enter your state.'

        if not postal_code:
            errors['postal_code'] = 'Please enter your PIN code.'
        elif not postal_code.isdigit() or len(postal_code) != 6:
            errors['postal_code'] = 'Please enter a valid 6-digit PIN code.'

        if not password:
            errors['password'] = 'Please create a password.'

        if password != confirm_password:
            errors['confirm_password'] = 'Passwords do not match.'

        if profile_picture and profile_picture.size > 2 * 1024 * 1024:
            errors['profile_picture'] = 'Image must be smaller than 2 MB.'

        try:
            if password:
                validate_password(password)
        except ValidationError as error:
            errors['password'] = ' '.join(error.messages)

        if errors:
            return JsonResponse({
                'success': False,
                'errors': errors
            })

        try:
            with transaction.atomic():

                invitation = Invitation.objects.select_for_update().get(
                    invitation_code=invitation_code
                )

                if not invitation.is_valid():
                    return JsonResponse({
                        'success': False,
                        'message': 'This invitation has expired or has already been used.'
                    })

                if User.objects.filter(email__iexact=invitation.email).exists():
                    return JsonResponse({
                        'success': False,
                        'message': 'This email is already registered.'
                    })

                if User.objects.filter(username__iexact=username).exists():
                    return JsonResponse({
                        'success': False,
                        'errors': {
                            'username': 'This username is already taken.'
                        }
                    })

                user = User(
                    username=username,
                    email=invitation.email,
                    first_name=first_name,
                    last_name=last_name,
                    phone=phone,
                    address=address,
                    city=city,
                    state=state,
                    postal_code=postal_code,
                    role='MANAGER',
                    company=invitation.company,
                    department=invitation.department,
                    designation=invitation.designation
                )

                user.set_password(password)

                if profile_picture:
                    user.profile_picture = profile_picture

                user.save()
                department = invitation.department
                department.manager = user
                department.save()

                invitation.is_used = True

                invitation.used_at = timezone.now()
                invitation.save()

            request.session.pop(session_key, None)
            login(request, user)

            return JsonResponse({
                'success': True,
                'message': 'Manager account created successfully.',
                'redirect_url': reverse('dashboard-redirect')
            })

        except Exception:
            return JsonResponse({
                'success': False,
                'message': 'Unable to create your account. Please try again.'
            })

    return render(
        request,
        'organization/invitations/accept_manager_invitation.html',
        {'invitation': invitation}
    )
    
# VERIFY MANAGER OTP
def verify_manager_otp(request, invitation_code):

    invitation = get_object_or_404(
        Invitation,
        invitation_code=invitation_code
    )

    if not invitation.is_valid() or not invitation.company.is_active:
        return render(request, 'organization/invitations/invitation_expired.html')

    session_key = f'manager_invitation_{invitation_code}'
    registration_data = request.session.get(session_key)

    if not registration_data:
        messages.error(request, 'Please start the registration process again.')
        return redirect(
            'accept-manager-invitation',
            invitation_code=invitation_code
        )

    if timezone.now() > timezone.datetime.fromisoformat(
        registration_data['expires_at']
    ):
        request.session.pop(session_key, None)
        messages.error(request, 'OTP expired. Please request a new verification code.')
        return redirect(
            'accept-manager-invitation',
            invitation_code=invitation_code
        )

    if request.method == 'POST':

        otp = request.POST.get('otp', '').strip()

        attempts = registration_data.get('attempts', 0)

        if attempts >= 5:
            request.session.pop(session_key, None)
            messages.error(request, 'Too many incorrect attempts. Please start again.')
            return redirect(
                'accept-manager-invitation',
                invitation_code=invitation_code
            )

        if not check_password(otp, registration_data['otp']):

            registration_data['attempts'] = attempts + 1
            request.session[session_key] = registration_data

            messages.error(request, 'Incorrect OTP. Please try again.')

            return render(
                request,
                'organization/invitations/verify_manager_otp.html'
            )

        try:
            with transaction.atomic():

                invitation = Invitation.objects.select_for_update().get(
                    invitation_code=invitation_code
                )

                if not invitation.is_valid():
                    return render(
                        request,
                        'organization/invitations/invitation_expired.html'
                    )


                if User.objects.filter(
                    email__iexact=invitation.email
                ).exists():
                    messages.error(request, 'This email is already registered.')
                    return redirect('login-page')

                user = User(
                    username=f"manager_{secrets.token_hex(8)}",
                    email=invitation.email,
                    first_name=registration_data['first_name'],
                    last_name=registration_data['last_name'],
                    phone=registration_data['phone'],
                    role='MANAGER',
                    company=invitation.company
                )

                user.password = registration_data['password']
                user.save()

                invitation.is_used = True
                invitation.used_at = timezone.now()
                invitation.save()

            request.session.pop(session_key, None)

            messages.success(
                request,
                'Your Manager account has been created successfully. Please log in.'
            )

            return redirect('login-page')

        except Exception:
            messages.error(request, 'Unable to create your account. Please try again.')

    return render(
        request,
        'organization/invitations/verify_manager_otp.html'
    )

@login_required
@require_POST
def logout_view(request):
    logout(request)
    return redirect('login-page')

# DEPARTMENTS LIST
@login_required
def departments_list(request):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    departments = Department.objects.filter(
        company=request.user.company
    ).order_by('name')

    department_count = departments.count()
    active_count = departments.filter(is_active=True).count()

    # Paginate departments
    department_paginator = Paginator(departments, 10)

    department_page = department_paginator.get_page(
        request.GET.get('department_page')
    )

    return render(request, 'organization/departments/departments.html', {
        'departments': department_page,
        'department_page': department_page,
        'department_count': department_count,
        'active_count': active_count
    })


# ADD DEPARTMENT
@login_required
def add_department(request):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    if request.method == 'POST':

        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()

        if not name:
            messages.error(request, 'Please enter a department name.')

        elif Department.objects.filter(
            company=request.user.company,
            name__iexact=name
        ).exists():
            messages.error(request, 'This department already exists.')

        else:
            Department.objects.create(
                company=request.user.company,
                name=name,
                description=description,
                dashboard_mode=dashboard_mode
                )

            messages.success(request, 'Department added successfully.')
            return redirect('departments-list')

    return render(request, 'organization/forms/add_department.html', {
        'dashboard_mode_choices': Department.DASHBOARD_MODE_CHOICES
    })


# EDIT DEPARTMENT
@login_required
def edit_department(request, department_id):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    department = get_object_or_404(
        Department,
        id=department_id,
        company=request.user.company
    )

    if request.method == 'POST':

        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        dashboard_mode = request.POST.get('dashboard_mode', '').strip()

        if not name:
            messages.error(request, 'Please enter a department name.')

        elif Department.objects.filter(
            company=request.user.company,
            name__iexact=name
        ).exclude(id=department.id).exists():
            messages.error(request, 'This department already exists.')

        else:
            department.name = name
            department.description = description
            department.save()

            messages.success(request, 'Department updated successfully.')
            return redirect('departments-list')

    return render(request, 'organization/forms/edit_department.html', {
        'department': department
    })

# ACTIVATE / DEACTIVATE DEPARTMENT
@login_required
@require_POST
def toggle_department(request, department_id):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    department = get_object_or_404(
        Department,
        id=department_id,
        company=request.user.company
    )

    department.is_active = not department.is_active
    department.save()

    messages.success(
        request,
        'Department status updated successfully.'
    )

    return redirect('departments-list')


# MANAGER EMPLOYEE MANAGEMENT
@login_required
def team_members(request):

    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    department = request.user.department

    if not department:
        department = Department.objects.filter(
            manager=request.user,
            company=request.user.company
        ).first()

    employees = User.objects.none()
    invitations = Invitation.objects.none()

    if department:

        employees = User.objects.filter(
            company=request.user.company,
            department=department,
            role='EMPLOYEE'
        ).order_by('-created_at')

        invitations = Invitation.objects.filter(
            company=request.user.company,
            department=department,
            role='EMPLOYEE',
            is_used=False,
            expires_at__gt=timezone.now()
        ).order_by('-created_at')

    return render(request, 'organization/dashboard/team_members.html', {
        'employees': employees,
        'invitations': invitations,
        'department': department,
        'employee_count': employees.count(),
        'invitation_count': invitations.count()
    })

# EMPLOYEE DESIGNATIONS

EMPLOYEE_DESIGNATIONS = {
    'AI & Automation': [
        'AI Engineer',
        'Machine Learning Engineer',
        'Automation Engineer',
        'Data Scientist',
        'Prompt Engineer',
    ],
    'Client Success & Delivery': [
        'Client Success Specialist',
        'Delivery Coordinator',
        'Implementation Specialist',
        'Account Coordinator',
        'Customer Onboarding Specialist',
    ],
    'Cybersecurity': [
        'Security Analyst',
        'Penetration Tester',
        'SOC Analyst',
        'Vulnerability Researcher',
        'Information Security Specialist',
    ],
    'Finance & Operations': [
        'Accountant',
        'Financial Analyst',
        'Operations Executive',
        'Billing & Payroll Specialist',
        'Compliance Analyst',
    ],
    'Human Resources': [
        'HR Executive',
        'Talent Acquisition Specialist',
        'People Operations Coordinator',
        'Recruitment Specialist',
        'HR Generalist',
    ],
    'Product & Project Management': [
        'Associate Product Manager',
        'Project Coordinator',
        'Scrum Master',
        'Business Analyst',
        'Product Analyst',
    ],
    'Quality Assurance & Security Testing': [
        'QA Engineer',
        'Automation Test Engineer',
        'Manual QA Tester',
        'Security QA Engineer',
        'Performance Test Engineer',
    ],
    'Sales & Client Relations': [
        'Business Development Executive',
        'Client Relations Executive',
        'Account Executive',
        'Sales Specialist',
        'Partnership Coordinator',
    ],
    'Software Development': [
        'Software Developer',
        'Frontend Developer',
        'Backend Developer',
        'Full Stack Developer',
        'Python Developer',
        'Django Developer',
    ],
    'UI/UX Design': [
        'UI/UX Designer',
        'Product Designer',
        'Web Designer',
        'Graphic Designer',
        'Visual Designer',
    ],
    'Development': [
        'Python Developer',
        'Django Developer',
        'Frontend Developer',
        'Backend Developer',
        'Full Stack Developer',
        'Software Developer',
        'QA Tester',
    ],
    'Digital Marketing': [
        'SEO Executive',
        'Social Media Executive',
        'Content Writer',
        'Digital Marketing Executive',
        'Marketing Analyst',
    ],
}

# ADD EMPLOYEE
@login_required
def add_employee(request):

    user = request.user

    if user.role not in ['BUSINESS_OWNER', 'MANAGER']:
        return redirect('dashboard-redirect')

    departments = Department.objects.filter(
        company=user.company,
        is_active=True
    ).order_by('name')

    department = None
    can_choose_department = False

    if user.role == 'BUSINESS_OWNER':

        can_choose_department = True

    elif user.role == 'MANAGER':

        manager_department = user.department

        if not manager_department:
            manager_department = Department.objects.filter(
                manager=user,
                company=user.company
            ).first()

        if not manager_department:
            return redirect('dashboard-redirect')

        if manager_department.name.strip().lower() in [
            'human resources',
            'hr'
        ]:

            can_choose_department = True
            department = manager_department

        else:
            return redirect('dashboard-redirect')

    designations = []

    if request.method == 'POST':

        email = request.POST.get('email', '').strip().lower()
        designation = request.POST.get('designation', '').strip()

        if can_choose_department:

            department_id = request.POST.get('department')

            department = get_object_or_404(
                Department,
                id=department_id,
                company=user.company,
                is_active=True
            )

        if not email or not designation or not department:
            messages.error(request, 'Please fill in all fields.')
            return redirect('add-employee')

        designations = EMPLOYEE_DESIGNATIONS.get(
            department.name,
            []
        )

        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, 'Please enter a valid email address.')
            return redirect('add-employee')

        if designation not in designations:
            messages.error(
                request,
                'Please select a valid designation for this department.'
            )
            return redirect('add-employee')

        if User.objects.filter(email__iexact=email).exists():
            messages.error(
                request,
                'An account with this email already exists.'
            )
            return redirect('add-employee')

        existing_invitation = Invitation.objects.filter(
            company=user.company,
            email__iexact=email,
            role='EMPLOYEE',
            is_used=False,
            expires_at__gt=timezone.now()
        ).exists()

        if existing_invitation:
            messages.error(
                request,
                'An active invitation already exists for this email.'
            )
            return redirect('add-employee')

        invitation = Invitation.objects.create(
            company=user.company,
            email=email,
            role='EMPLOYEE',
            department=department,
            designation=designation,
            invited_by=user,
            expires_at=timezone.now() + timedelta(days=2)
        )

        invitation_link = request.build_absolute_uri(
            reverse(
                'accept-employee-invitation',
                args=[invitation.invitation_code]
            )
        )

        try:

            send_mail(
                subject='Invitation to join OrbiFlow',
                message=(
                    f'You have been invited to join '
                    f'{user.company.name}.\n\n'
                    f'Your Department: {department.name}\n'
                    f'Your Designation: {designation}\n'
                    f'Your Role: Employee\n\n'
                    f'Click the link below to create your account:\n'
                    f'{invitation_link}\n\n'
                    f'This invitation expires in 2 days.'
                ),
                from_email=None,
                recipient_list=[email],
                fail_silently=False
            )

            messages.success(
                request,
                'Employee invitation sent successfully.'
            )

        except Exception:

            invitation.delete()

            messages.error(
                request,
                'Unable to send invitation email. Check your email settings.'
            )

        return redirect('team-members')

    if department:
        designations = EMPLOYEE_DESIGNATIONS.get(
            department.name,
            []
        )

    return render(
        request,
        'organization/forms/add_employee.html',
        {
            'department': department,
            'departments': departments,
            'designations': designations,
            'designations_by_department': EMPLOYEE_DESIGNATIONS,
            'can_choose_department': can_choose_department
        }
    )

# ACCEPT EMPLOYEE INVITATION
def accept_employee_invitation(request, invitation_code):

    invitation = get_object_or_404(
        Invitation,
        invitation_code=invitation_code,
        role='EMPLOYEE'
    )

    if (
        not invitation.is_valid()
        or not invitation.company.is_active
        or not invitation.department
        or not invitation.department.is_active
    ):
        return render(request, 'organization/invitations/invitation_expired.html')

    session_key = f'employee_invitation_{invitation_code}'

    # SEND OTP
    if request.method == 'POST' and request.POST.get('action') == 'send_otp':

        otp = str(secrets.randbelow(900000) + 100000)

        try:
            send_mail(
                subject='OrbiFlow - Email Verification',
                message=(
                    f'Your OrbiFlow verification code is: {otp}\n\n'
                    'This OTP is valid for 10 minutes.\n'
                    'Do not share this code with anyone.'
                ),
                from_email=None,
                recipient_list=[invitation.email],
                fail_silently=False
            )

            request.session[session_key] = {
                'otp': make_password(otp),
                'expires_at': (
                    timezone.now() + timedelta(minutes=10)
                ).isoformat(),
                'attempts': 0,
                'verified': False
            }

            return JsonResponse({
                'success': True,
                'message': 'OTP sent successfully to your email.'
            })

        except Exception:
            return JsonResponse({
                'success': False,
                'message': 'Unable to send OTP. Please try again.'
            })

    # VERIFY OTP
    if request.method == 'POST' and request.POST.get('action') == 'verify_otp':

        registration_data = request.session.get(session_key)

        if not registration_data:
            return JsonResponse({
                'success': False,
                'message': 'Please request an OTP first.'
            })

        expiry = timezone.datetime.fromisoformat(
            registration_data['expires_at']
        )

        if timezone.now() > expiry:
            request.session.pop(session_key, None)

            return JsonResponse({
                'success': False,
                'message': 'OTP expired. Please request a new OTP.'
            })

        if registration_data.get('attempts', 0) >= 5:
            request.session.pop(session_key, None)

            return JsonResponse({
                'success': False,
                'message': 'Too many incorrect attempts. Please request a new OTP.'
            })

        otp = request.POST.get('otp', '').strip()

        if not check_password(otp, registration_data['otp']):

            registration_data['attempts'] += 1
            request.session[session_key] = registration_data

            return JsonResponse({
                'success': False,
                'message': 'Incorrect OTP. Please try again.'
            })

        registration_data['verified'] = True
        registration_data.pop('otp', None)

        request.session[session_key] = registration_data

        return JsonResponse({
            'success': True,
            'message': 'Email verified successfully.'
        })

    # CREATE EMPLOYEE ACCOUNT
    if request.method == 'POST' and request.POST.get('action') == 'create_account':

        otp_required = getattr(settings, 'ENABLE_OTP_VERIFICATION', True)
        registration_data = request.session.get(session_key)

        if otp_required and (not registration_data or not registration_data.get('verified')):
            return JsonResponse({
                'success': False,
                'message': 'Please verify your email before creating your account.'
            })

        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        username = request.POST.get('username', '').strip()
        phone = request.POST.get('phone', '').strip()

        address = request.POST.get('address', '').strip()
        city = request.POST.get('city', '').strip()
        state = request.POST.get('state', '').strip()
        postal_code = request.POST.get('postal_code', '').strip()

        password = request.POST.get('password', '')
        confirm_password = request.POST.get('confirm_password', '')

        profile_picture = request.FILES.get('profile_picture')

        errors = {}

        if not first_name:
            errors['first_name'] = 'Please enter your first name.'

        if not last_name:
            errors['last_name'] = 'Please enter your last name.'

        if not username:
            errors['username'] = 'Please choose a username.'
        elif (
            len(username) < 3
            or len(username) > 30
            or not username.replace('_', '').isalnum()
        ):
            errors['username'] = 'Username must be 3–30 characters and contain only letters, numbers or underscores.'
        elif User.objects.filter(username__iexact=username).exists():
            errors['username'] = 'This username is already taken.'

        if not phone:
            errors['phone'] = 'Please enter your phone number.'
        elif (
            not phone.replace('+', '').replace('-', '').replace(' ', '').isdigit()
            or len(phone.replace('+', '').replace('-', '').replace(' ', '')) < 7
        ):
            errors['phone'] = 'Please enter a valid phone number.'

        if not address:
            errors['address'] = 'Please enter your address.'

        if not city:
            errors['city'] = 'Please enter your city.'

        if not state:
            errors['state'] = 'Please enter your state.'

        if not postal_code:
            errors['postal_code'] = 'Please enter your PIN code.'
        elif not postal_code.isdigit() or len(postal_code) != 6:
            errors['postal_code'] = 'Please enter a valid 6-digit PIN code.'

        if not password:
            errors['password'] = 'Please create a password.'

        if password != confirm_password:
            errors['confirm_password'] = 'Passwords do not match.'

        if profile_picture and profile_picture.size > 2 * 1024 * 1024:
            errors['profile_picture'] = 'Image must be smaller than 2 MB.'

        try:
            if password:
                validate_password(password)
        except ValidationError as error:
            errors['password'] = ' '.join(error.messages)

        if errors:
            return JsonResponse({
                'success': False,
                'errors': errors
            })

        try:
            with transaction.atomic():

                invitation = Invitation.objects.select_for_update().get(
                    invitation_code=invitation_code,
                    role='EMPLOYEE'
                )

                if not invitation.is_valid():
                    return JsonResponse({
                        'success': False,
                        'message': 'This invitation has expired or has already been used.'
                    })

                if User.objects.filter(email__iexact=invitation.email).exists():
                    return JsonResponse({
                        'success': False,
                        'message': 'This email is already registered.'
                    })

                if User.objects.filter(username__iexact=username).exists():
                    return JsonResponse({
                        'success': False,
                        'errors': {
                            'username': 'This username is already taken.'
                        }
                    })

                user = User(
                    username=username,
                    email=invitation.email,
                    first_name=first_name,
                    last_name=last_name,
                    phone=phone,
                    address=address,
                    city=city,
                    state=state,
                    postal_code=postal_code,
                    role='EMPLOYEE',
                    company=invitation.company,
                    department=invitation.department,
                    designation=invitation.designation
                )

                user.set_password(password)

                if profile_picture:
                    user.profile_picture = profile_picture

                user.save()

                invitation.is_used = True
                invitation.used_at = timezone.now()
                invitation.save()

            request.session.pop(session_key, None)
            login(request, user)

            return JsonResponse({
                'success': True,
                'message': 'Employee account created successfully.',
                'redirect_url': reverse('dashboard-redirect')
            })

        except Exception:
            return JsonResponse({
                'success': False,
                'message': 'Unable to create your account. Please try again.'
            })
    return render(
        request,
        'organization/invitations/accept_employee_invitation.html',
        {'invitation': invitation}
    )

@login_required
def employees_list(request):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    company = request.user.company

    departments = Department.objects.filter(
        company=company
    ).select_related('manager').annotate(
        emp_count=Count(
            'members',
            filter=Q(members__role='EMPLOYEE', members__company=company)
        )
    ).order_by('name')

    selected_dept_id = request.GET.get('dept')
    selected_department = None

    if selected_dept_id:
        selected_department = get_object_or_404(
            Department.objects.select_related('manager'),
            id=selected_dept_id,
            company=company
        )

    employees = User.objects.filter(
        company=company,
        role='EMPLOYEE'
    ).select_related('department').order_by('-created_at')

    invitations = Invitation.objects.filter(
        company=company,
        role='EMPLOYEE',
        is_used=False,
        expires_at__gt=timezone.now()
    ).select_related('department').order_by('-created_at')

    if selected_department:
        employees = employees.filter(department=selected_department)
        invitations = invitations.filter(department=selected_department)

    employee_count = employees.count()
    invitation_count = invitations.count()

    # Paginate employees
    employee_paginator = Paginator(employees, 10)
    employee_page = employee_paginator.get_page(
        request.GET.get('employee_page')
    )

    # Paginate invitations separately
    invitation_paginator = Paginator(invitations, 10)
    invitation_page = invitation_paginator.get_page(
        request.GET.get('invitation_page')
    )

    return render(request, 'organization/employees/employees.html', {
        'departments': departments,
        'selected_department': selected_department,

        'employees': employee_page,
        'employee_page': employee_page,
        'employee_count': employee_count,

        'invitations': invitation_page,
        'invitation_page': invitation_page,
        'invitation_count': invitation_count,
    })


@login_required
@require_POST
def toggle_staff_status(request, user_id):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    staff_member = get_object_or_404(
        User,
        id=user_id,
        company=request.user.company,
        role__in=['MANAGER', 'EMPLOYEE']
    )

    staff_member.is_active = not staff_member.is_active
    staff_member.save(update_fields=['is_active'])

    status_label = 'activated' if staff_member.is_active else 'deactivated'
    messages.success(
        request,
        f'{staff_member.get_full_name() or staff_member.username} has been {status_label}.'
    )

    return redirect(request.META.get('HTTP_REFERER') or 'employees-list')


@login_required
@require_POST
def remove_staff_member(request, user_id):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    staff_member = get_object_or_404(
        User,
        id=user_id,
        company=request.user.company,
        role__in=['MANAGER', 'EMPLOYEE']
    )

    name = staff_member.get_full_name() or staff_member.username

    if staff_member.role == 'MANAGER':
        Department.objects.filter(
            company=request.user.company,
            manager=staff_member
        ).update(manager=None)

    try:
        staff_member.delete()
        messages.success(request, f'{name} has been removed from your organization.')
    except ProtectedError:
        staff_member.company = None
        staff_member.department = None
        staff_member.is_active = False
        staff_member.save(update_fields=['company', 'department', 'is_active'])
        messages.success(request, f'{name} has been unassigned and deactivated.')

    return redirect(request.META.get('HTTP_REFERER') or 'employees-list')

@login_required
def crm_customers_list(request):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    company = request.user.company
    customers = Customer.objects.filter(company=company).order_by('-created_at')

    selected_status = request.GET.get('status', '')
    search_query = request.GET.get('q', '').strip()

    if selected_status:
        customers = customers.filter(status=selected_status)
    if search_query:
        customers = customers.filter(
            Q(name__icontains=search_query) |
            Q(email__icontains=search_query) |
            Q(organization_name__icontains=search_query)
        )

    all_customers = Customer.objects.filter(company=company)

    return render(request, 'organization/customers/crm_customers.html', {
        'customers': customers,
        'selected_status': selected_status,
        'search_query': search_query,
        'status_choices': Customer.STATUS_CHOICES,
        'total_count': all_customers.count(),
        'active_count': all_customers.filter(status='ACTIVE').count(),
        'lead_count': all_customers.filter(status='LEAD').count(),
        'inactive_count': all_customers.filter(status='INACTIVE').count(),
    })


@login_required
def customers_list(request):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    User = get_user_model()
    company = request.user.company

    base_qs = User.objects.filter(
        role='CUSTOMER'
    ).filter(
        Q(company=company) | Q(company__isnull=True)
    )

    customers = base_qs.order_by('-date_joined')

    selected_status = request.GET.get('status', '')
    search_query = request.GET.get('q', '').strip()

    if selected_status == 'active':
        customers = customers.filter(is_active=True)
    elif selected_status == 'inactive':
        customers = customers.filter(is_active=False)

    if search_query:
        customers = customers.filter(
            Q(first_name__icontains=search_query) |
            Q(last_name__icontains=search_query) |
            Q(username__icontains=search_query) |
            Q(email__icontains=search_query)
        )

    return render(request, 'organization/customers/customers.html', {
        'customers': customers,
        'selected_status': selected_status,
        'search_query': search_query,
        'total_count': base_qs.count(),
        'active_count': base_qs.filter(is_active=True).count(),
        'inactive_count': base_qs.filter(is_active=False).count(),
    })


@login_required
@require_POST
def toggle_customer_status(request, customer_id):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    User = get_user_model()
    customer = get_object_or_404(
        User,
        Q(company=request.user.company) | Q(company__isnull=True),
        id=customer_id,
        role='CUSTOMER'
    )
    customer.is_active = not customer.is_active
    customer.save(update_fields=['is_active'])

    state = 'activated' if customer.is_active else 'deactivated'
    messages.success(request, f'Customer "{customer.get_full_name() or customer.username}" {state}.')
    return redirect('customers-list')


@login_required
@require_POST
def update_customer_status(request, customer_id):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    customer = get_object_or_404(Customer, id=customer_id, company=request.user.company)
    new_status = request.POST.get('status')
    valid_statuses = [choice[0] for choice in Customer.STATUS_CHOICES]

    if new_status in valid_statuses:
        customer.status = new_status
        customer.save(update_fields=['status', 'updated_at'])
        messages.success(request, f'Status for "{customer.name}" updated to {customer.get_status_display()}.')

    return redirect('crm-customers-list')


@login_required
@require_POST
def delete_customer(request, customer_id):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    customer = get_object_or_404(Customer, id=customer_id, company=request.user.company)
    name = customer.name
    customer.delete()
    messages.success(request, f'Customer "{name}" removed.')
    return redirect('crm-customers-list')


@login_required
def owner_reports(request):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    User = get_user_model()
    company = request.user.company

    departments = Department.objects.filter(company=company).select_related('manager').prefetch_related('members')
    managers_count = User.objects.filter(company=company, role='MANAGER').count()
    employees_count = User.objects.filter(company=company, role='EMPLOYEE').count()
    customers_count = User.objects.filter(role='CUSTOMER').filter(
        Q(company=company) | Q(company__isnull=True)
    ).count()

    total_projects = 0
    active_projects = 0
    completed_projects = 0
    total_tasks = 0
    completed_tasks = 0
    pending_tasks = 0

    try:
        from projects.models import Project, Task
        projects_qs = Project.objects.filter(company=company)
        total_projects = projects_qs.count()
        active_projects = projects_qs.filter(status__in=['IN_PROGRESS', 'ACTIVE', 'ONGOING']).count()
        completed_projects = projects_qs.filter(status='COMPLETED').count()

        tasks_qs = Task.objects.filter(project__company=company)
        total_tasks = tasks_qs.count()
        completed_tasks = tasks_qs.filter(status__in=['COMPLETED', 'DONE']).count()
        pending_tasks = total_tasks - completed_tasks
    except Exception:
        pass

    task_completion_rate = round((completed_tasks / total_tasks) * 100) if total_tasks > 0 else 0

    return render(request, 'organization/dashboard/reports.html', {
        'company': company,
        'departments': departments,
        'total_departments': departments.count(),
        'active_departments': departments.filter(is_active=True).count(),
        'managers_count': managers_count,
        'employees_count': employees_count,
        'total_staff': managers_count + employees_count,
        'customers_count': customers_count,
        'total_projects': total_projects,
        'active_projects': active_projects,
        'completed_projects': completed_projects,
        'total_tasks': total_tasks,
        'completed_tasks': completed_tasks,
        'pending_tasks': pending_tasks,
        'task_completion_rate': task_completion_rate,
    })

@login_required
def owner_settings(request):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    company = request.user.company

    if request.method == 'POST' and company:
        name = request.POST.get('name', '').strip()
        if not name:
            messages.error(request, 'Company name is required.')
            return redirect('owner-settings')

        company.name = name

        optional_fields = [
            'email', 'phone', 'website', 'address',
            'industry', 'description', 'city', 'state', 'country'
        ]
        for field in optional_fields:
            if hasattr(company, field) and field in request.POST:
                setattr(company, field, request.POST.get(field, '').strip())

        if hasattr(company, 'logo') and 'logo' in request.FILES:
            company.logo = request.FILES['logo']

        company.save()
        messages.success(request, 'Company settings updated successfully.')
        return redirect('owner-settings')

    return render(request, 'organization/dashboard/settings.html', {
        'company': company,
    })

@login_required
def owner_careers(request):
    if getattr(request.user, 'role', '') != 'BUSINESS_OWNER':
        return redirect('dashboard')

    company = request.user.company
    departments = Department.objects.filter(company=company)
    vacancies = JobVacancy.objects.filter(
        Q(department__company=company) | Q(created_by__company=company)
    ).select_related('department').distinct()
    applications = JobApplication.objects.filter(
        vacancy__in=vacancies
    ).select_related('vacancy')

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'create_vacancy':
            dept_id = request.POST.get('department')
            department = departments.filter(id=dept_id).first() if dept_id else None
            JobVacancy.objects.create(
                title=request.POST.get('title', '').strip(),
                department=department,
                description=request.POST.get('description', '').strip(),
                responsibilities=request.POST.get('responsibilities', '').strip(),
                qualifications=request.POST.get('qualifications', '').strip(),
                skills=request.POST.get('skills', '').strip(),
                experience=request.POST.get('experience', '').strip(),
                employment_type=request.POST.get('employment_type', 'full_time'),
                salary_range=request.POST.get('salary_range', '').strip(),
                location=request.POST.get('location', '').strip(),
                openings=int(request.POST.get('openings') or 1),
                deadline=request.POST.get('deadline'),
                is_published=request.POST.get('is_published') == 'on',
                created_by=request.user,
            )
            messages.success(request, 'Job vacancy created successfully.')
            return redirect('owner-careers')

        elif action == 'toggle_publish':
            vacancy = get_object_or_404(vacancies, id=request.POST.get('vacancy_id'))
            vacancy.is_published = not vacancy.is_published
            vacancy.save(update_fields=['is_published'])
            messages.success(request, f'Updated status for {vacancy.title}.')
            return redirect('owner-careers')

        elif action == 'update_status':
            application = get_object_or_404(applications, id=request.POST.get('application_id'))
            new_status = request.POST.get('status')
            valid_statuses = dict(JobApplication.STATUS_CHOICES).keys()
            if new_status in valid_statuses:
                application.status = new_status
                application.save(update_fields=['status'])
                messages.success(request, f'Updated {application.full_name} to {application.get_status_display()}.')
            return redirect('owner-careers')

    return render(request, 'organization/dashboard/careers.html', {
        'company': company,
        'departments': departments,
        'vacancies': vacancies,
        'applications': applications,
        'employment_types': JobVacancy.EMPLOYMENT_TYPES,
        'status_choices': JobApplication.STATUS_CHOICES,
        'published_count': vacancies.filter(is_published=True).count(),
        'shortlisted_count': applications.filter(status__in=['shortlisted', 'interview_scheduled', 'selected', 'hired']).count(),
    })

@login_required
def owner_ai_assistant(request):
    if getattr(request.user, 'role', '') != 'BUSINESS_OWNER':
        return redirect('dashboard')

    return render(request, 'organization/dashboard/ai_assistant.html', {
        'company': request.user.company,
    })