import secrets
from datetime import timedelta

from django.contrib.auth.hashers import make_password, check_password
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.core.exceptions import ValidationError

import json
import random
from django.contrib.auth import get_user_model, logout
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from accounts.forms import ProfileForm
from organization.models import CustomerRelationship, Department
from projects.models import Project, ProjectRequest, Task, WorkSubmission
from django.utils import timezone

EMAIL_CHANGE_OTP_SESSION_KEY = 'customer_email_change_otp'


def home(request):
    return render(request, 'core/public/home.html')


def about(request):
    return render(request, 'core/public/about.html')


def services(request):
    return render(request, 'core/public/services.html')


def industries(request):
    return render(request, 'core/public/industries.html')


def projects(request):
    return render(request, 'core/public/projects.html')


def project_details(request):
    return render(request, 'core/public/project-details.html')


def blog(request):
    return render(request, 'core/public/blog.html')


def blog_details(request):
    return render(request, 'core/public/blog-details.html')


def contact(request):
    return render(request, 'core/public/contact.html')


def _resolve_manager_department(user):
    if not user or not user.company:
        return user.department if user else None
    return user.department or Department.objects.filter(
        manager=user,
        company=user.company,
        is_active=True
    ).first()


@login_required
def owner_dashboard(request):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    user = request.user
    company = user.company

    User = get_user_model()

    # Default values
    total_departments = 0
    total_managers = 0
    total_employees = 0
    active_projects = 0
    pending_tasks = 0
    recent_departments = []

    if company:

        # Department count
        departments = Department.objects.filter(
            company=company,
            is_active=True
        )

        total_departments = departments.count()

        # Recent departments
        recent_departments = departments.order_by('-id')[:5]

        # Manager count
        total_managers = User.objects.filter(
            company=company,
            role='MANAGER',
            is_active=True
        ).count()

        # Employee count
        total_employees = User.objects.filter(
            company=company,
            role='EMPLOYEE',
            is_active=True
        ).count()

        # Active projects
        active_projects = Project.objects.filter(
            company=company,
            status__in=[
                'NOT_STARTED',
                'IN_PROGRESS',
                'ON_HOLD'
            ]
        ).count()

        # Pending tasks
        pending_tasks = Task.objects.filter(
            company=company,
            status='TODO'
        ).count()

    context = {
        'total_departments': total_departments,
        'total_managers': total_managers,
        'total_employees': total_employees,
        'active_projects': active_projects,
        'pending_tasks': pending_tasks,
        'recent_departments': recent_departments,
    }

    return render(
        request,
        'core/dashboards/owner_dashboard.html',
        context
    )


@login_required
def manager_dashboard(request):
    if not request.user.is_authenticated:
        return redirect('login-page')

    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    user = request.user
    company = user.company
    department = _resolve_manager_department(user)

    valid_dashboard_modes = {
        'product_project',
        'development',
        'qa_security',
        'client_success',
        'hr',
    }

    dashboard_mode = (
        department.dashboard_mode
        if department and department.dashboard_mode in valid_dashboard_modes
        else 'general'
    )


    User = get_user_model()
    team_members = User.objects.none()
    if department and company:
        team_members = User.objects.filter(
            company=company,
            department=department,
            role='EMPLOYEE',
            is_active=True
        )

    projects_qs = Project.objects.filter(company=company) if company else Project.objects.none()
    if department:
        dept_projects = projects_qs.filter(Q(department=department) | Q(project_manager=user)).distinct()
        projects_qs = dept_projects

    tasks_qs = Task.objects.filter(company=company) if company else Task.objects.none()
    if department:
        tasks_qs = tasks_qs.filter(Q(department=department) | Q(project__in=projects_qs)).distinct()

    task_status_filter = request.GET.get('task_status', '').strip()
    valid_task_statuses = {choice[0] for choice in Task.STATUS_CHOICES}
    filtered_tasks_qs = tasks_qs.filter(status=task_status_filter) if task_status_filter in valid_task_statuses else tasks_qs

    submissions_qs = WorkSubmission.objects.filter(
        task__company=company
    )

    if department:
        submissions_qs = submissions_qs.filter(
            Q(task__department=department) |
            Q(task__project__department=department) |
            Q(task__project__project_manager=user)
        ).distinct()
    else:
        submissions_qs = submissions_qs.filter(
            Q(task__created_by=user) |
            Q(task__project__project_manager=user)
        ).distinct()
    requests_qs = ProjectRequest.objects.filter(company=company) if company else ProjectRequest.objects.none()

    if department:
        if dashboard_mode == 'product_project':
            requests_qs = requests_qs.filter(
                Q(department=department) | Q(department__isnull=True)
        )
        else:
            requests_qs = requests_qs.filter(department=department)

    today = timezone.now().date()
    active_projects = projects_qs.filter(status__in=['NOT_STARTED', 'IN_PROGRESS', 'ON_HOLD'])
    overdue_tasks = tasks_qs.filter(
        due_date__lt=today
    ).exclude(status='COMPLETED')

    review_tasks = tasks_qs.filter(status='IN_REVIEW')
    pending_requests = requests_qs.filter(status__in=['PENDING', 'UNDER_REVIEW', 'MORE_INFO'])
    manager_project_requests = requests_qs.filter(
    status__in=['PENDING', 'UNDER_REVIEW', 'MORE_INFO', 'APPROVED']
    )
    client_projects = projects_qs.select_related('customer').exclude(customer__isnull=True)
    upcoming_deadlines = projects_qs.filter(
        deadline__gte=today
    ).exclude(status='COMPLETED').order_by('deadline')[:6]

    context = {
        'department': department,
        'dashboard_mode': dashboard_mode,
        'today': today,
        'task_status_filter': task_status_filter,
        'team_members': team_members.order_by('first_name', 'username'),
        'company_projects': projects_qs.order_by('-created_at'),
        'team_count': team_members.count(),
        'active_projects_count': active_projects.count(),
        'assigned_tasks_count': tasks_qs.count(),
        'overdue_tasks_count': overdue_tasks.count(),
        'review_tasks_count': review_tasks.count(),
        'submission_pending_count': submissions_qs.filter(status='PENDING').count(),
        'submission_approved_count': submissions_qs.filter(status='APPROVED').count(),
        'submission_changes_count': submissions_qs.filter(status='CHANGES_REQUESTED').count(),
        'pending_requests_count': pending_requests.count(),
        'client_projects_count': client_projects.count(),
        'recent_projects': projects_qs.order_by('-created_at')[:6],
        'department_tasks': filtered_tasks_qs.select_related('assigned_to', 'project').order_by('due_date', '-created_at')[:10],
        'recent_tasks': tasks_qs.select_related('assigned_to', 'project').order_by('-updated_at')[:6],
        'review_tasks': review_tasks.select_related('assigned_to', 'project')[:6],
        'pending_requests': pending_requests.select_related(
            'requested_by',
        'department'
         ).order_by('-created_at')[:10],
                'manager_project_requests': manager_project_requests.select_related(
            'requested_by',
            'department'
        ).order_by('-created_at')[:10],

        'client_projects': client_projects.order_by('-created_at')[:6],
        'upcoming_deadlines': upcoming_deadlines,
    }
    return render(request, 'core/dashboards/manager_dashboard.html', context)


@login_required
def employee_dashboard(request):

    if request.user.role != 'EMPLOYEE':
        return redirect('dashboard-redirect')

    user = request.user
    today = timezone.localdate()

    # Employee's assigned tasks
    tasks = Task.objects.filter(
        assigned_to=user,
        company=user.company
    ).select_related('project', 'department')

    # Task statistics
    total_tasks = tasks.count()

    completed_tasks = tasks.filter(
        status='COMPLETED'
    ).count()

    in_progress_tasks = tasks.filter(
        status='IN_PROGRESS'
    ).count()

    pending_tasks = tasks.filter(
        status='TODO'
    ).count()

    # Upcoming task deadlines
    upcoming_tasks = tasks.filter(
        due_date__gte=today
    ).exclude(
        status='COMPLETED'
    ).order_by('due_date')

    # Projects connected to employee's assigned tasks
    projects = Project.objects.filter(
        tasks__assigned_to=user,
        company=user.company
    ).distinct().select_related('department')

    context = {
        'department': user.department,
        'total_tasks': total_tasks,
        'completed_tasks': completed_tasks,
        'in_progress_tasks': in_progress_tasks,
        'pending_tasks': pending_tasks,
        'upcoming_tasks': upcoming_tasks[:5],
        'recent_tasks': tasks.order_by('-created_at')[:5],
        'employee_projects': projects,
    }

    return render(
        request,
        'core/dashboards/employee_dashboard.html',
        context
    )


@login_required
def customer_dashboard(request):

    if request.user.role != 'CUSTOMER':
        return redirect('dashboard-redirect')

    user = request.user

    # Get projects belonging to the logged-in customer
    customer_projects = Project.objects.filter(
        customer=user
    )

    # Project statistics
    total_projects = customer_projects.count()

    ongoing_projects = customer_projects.filter(
        status__in=[
            'NOT_STARTED',
            'IN_PROGRESS',
            'ON_HOLD'
        ]
    ).count()

    completed_projects = customer_projects.filter(
        status='COMPLETED'
    ).count()

    context = {
        'total_projects': total_projects,
        'ongoing_projects': ongoing_projects,
        'completed_projects': completed_projects,
        'new_updates': 0,
    }

    return render(
        request,
        'core/dashboards/customer_dashboard.html',
        context
    )


def profile_page(request):
    if not request.user.is_authenticated:
        return redirect('login-page')

    user = request.user

    if request.method == 'POST':
        form = ProfileForm(
            request.POST,
            request.FILES,
            instance=user
        )

        if form.is_valid():
            form.save()
            return redirect('profile-page')

    else:
        form = ProfileForm(instance=user)

    customer_companies = []

    if user.role == 'CUSTOMER':
        customer_companies = CustomerRelationship.objects.filter(
            customer=user
        ).select_related('company')

    template = (
        'core/dashboards/customer_profile.html'
        if user.role == 'CUSTOMER'
        else 'core/dashboards/profile.html'
    )

    return render(request, template, {
        'form': form,
        'customer_companies': customer_companies
    })

@login_required
@require_POST
def send_email_change_otp(request):

    user = request.user

    if user.role != 'CUSTOMER':
        return JsonResponse({
            'success': False,
            'message': 'Only customer accounts can change their email.'
        }, status=403)

    new_email = request.POST.get('email', '').strip().lower()

    try:
        validate_email(new_email)
    except ValidationError:
        return JsonResponse({
            'success': False,
            'message': 'Please enter a valid email address.'
        }, status=400)

    if new_email == user.email.lower():
        return JsonResponse({
            'success': False,
            'message': 'This is already your current email address.'
        }, status=400)

    User = get_user_model()

    if User.objects.filter(email__iexact=new_email).exclude(
        pk=user.pk
    ).exists():
        return JsonResponse({
            'success': False,
            'message': 'This email is already registered.'
        }, status=400)

    otp = str(secrets.randbelow(900000) + 100000)

    try:
        send_mail(
            subject='OrbiFlow - Email Change Verification',
            message=(
                f'Your email change verification code is: {otp}\n\n'
                'This OTP is valid for 10 minutes.\n'
                'Do not share this code with anyone.'
            ),
            from_email=None,
            recipient_list=[new_email],
            fail_silently=False
        )

    except Exception:
        return JsonResponse({
            'success': False,
            'message': 'Unable to send OTP. Please try again.'
        }, status=500)

    request.session[EMAIL_CHANGE_OTP_SESSION_KEY] = {
        'user_id': user.pk,
        'email': new_email,
        'otp': make_password(otp),
        'expires_at': (
            timezone.now() + timedelta(minutes=10)
        ).isoformat(),
        'attempts': 0,
    }

    return JsonResponse({
        'success': True,
        'message': 'Verification code sent to your new email.'
    })


@login_required
@require_POST
def verify_email_change_otp(request):

    user = request.user

    if user.role != 'CUSTOMER':
        return JsonResponse({
            'success': False,
            'message': 'Only customer accounts can change their email.'
        }, status=403)

    otp_data = request.session.get(
        EMAIL_CHANGE_OTP_SESSION_KEY
    )

    if not otp_data:
        return JsonResponse({
            'success': False,
            'message': 'Please request a verification code first.'
        }, status=400)

    if otp_data.get('user_id') != user.pk:
        request.session.pop(EMAIL_CHANGE_OTP_SESSION_KEY, None)

        return JsonResponse({
            'success': False,
            'message': 'Invalid verification session.'
        }, status=400)

    email = request.POST.get('email', '').strip().lower()
    otp = request.POST.get('otp', '').strip()

    if email != otp_data.get('email'):
        return JsonResponse({
            'success': False,
            'message': 'Email does not match the verification request.'
        }, status=400)

    expiry = timezone.datetime.fromisoformat(
        otp_data['expires_at']
    )

    if timezone.now() > expiry:
        request.session.pop(EMAIL_CHANGE_OTP_SESSION_KEY, None)

        return JsonResponse({
            'success': False,
            'message': 'OTP expired. Please request a new code.'
        }, status=400)

    if otp_data.get('attempts', 0) >= 5:
        request.session.pop(EMAIL_CHANGE_OTP_SESSION_KEY, None)

        return JsonResponse({
            'success': False,
            'message': 'Too many incorrect attempts. Request a new code.'
        }, status=400)

    if not check_password(otp, otp_data['otp']):

        otp_data['attempts'] += 1
        request.session[EMAIL_CHANGE_OTP_SESSION_KEY] = otp_data

        return JsonResponse({
            'success': False,
            'message': 'Incorrect verification code.'
        }, status=400)

    User = get_user_model()

    if User.objects.filter(email__iexact=email).exclude(
        pk=user.pk
    ).exists():
        request.session.pop(EMAIL_CHANGE_OTP_SESSION_KEY, None)

        return JsonResponse({
            'success': False,
            'message': 'This email is already registered.'
        }, status=400)

    user.email = email
    user.save(update_fields=['email'])

    request.session.pop(EMAIL_CHANGE_OTP_SESSION_KEY, None)

    return JsonResponse({
        'success': True,
        'message': 'Email address updated successfully.',
        'email': user.email
    })

@require_POST
def logout_view(request):
    logout(request)
    return redirect('login-page')


@login_required
@require_POST
def ai_assistant_chat(request):
    try:
        data = json.loads(request.body)
        message = data.get('message', '').strip().lower()
    except Exception:
        return JsonResponse({'reply': 'Invalid request.'}, status=400)

    if not message:
        return JsonResponse({'reply': 'Please type or say a question.'})

    user = request.user
    name = user.get_full_name() or user.username
    role = getattr(user, 'role', '')
    User = get_user_model()

    if any(w in message for w in ['good morning', 'morning']):
        return JsonResponse({'reply': random.choice([
            f"Good morning, {name}! Have a productive day ahead. How can I help you today?",
            f"Morning, {name}! Ready to tackle your workspace? What do you need?",
            f"Good morning! Hope your day is off to a great start, {name}. Ask me anything."
        ])})

    if any(w in message for w in ['good afternoon', 'afternoon']):
        return JsonResponse({'reply': random.choice([
            f"Good afternoon, {name}! How is your day going? What can I check for you?",
            f"Afternoon, {name}! Need an update on your workspace?",
            f"Good afternoon! Let me know what you'd like to review today."
        ])})

    if any(w in message for w in ['good evening', 'evening']):
        return JsonResponse({'reply': random.choice([
            f"Good evening, {name}! Wrapping things up? How can I assist?",
            f"Evening, {name}! Still going strong—what can I help you with?",
            f"Good evening! Ask me if you need a quick summary before signing off."
        ])})

    if any(w in message for w in ['good night', 'goodnight', 'gn']):
        return JsonResponse({'reply': random.choice([
            f"Good night, {name}! Get some good rest and see you tomorrow.",
            f"Sleep well, {name}! I'll be right here when you're back.",
            f"Good night! Take a well-deserved break, {name}."
        ])})

    if any(w in message for w in ['thank you', 'thanks', 'thx']):
        return JsonResponse({'reply': random.choice([
            "You're welcome! Let me know if you need anything else.",
            "Anytime! Happy to help.",
            "Glad I could help, " + name + "!"
        ])})

    if any(w in message for w in ['how are you', 'how r u', "what's up"]):
        return JsonResponse({'reply': random.choice([
            f"Doing great, {name}! Ready to help you with your workspace.",
            "All systems running smoothly! What can I look up for you?",
            f"I'm doing well, thanks for asking, {name}! How can I assist you?"
        ])})

    if any(w in message for w in ['who are you', 'your name']):
        return JsonResponse({'reply': random.choice([
            "I'm Orbi, your personal OrbiFlow workspace assistant.",
            "My name is Orbi! I help you check your workspace data safely and quickly.",
            "I'm Orbi—built right into OrbiFlow to assist you with your role."
        ])})

    if any(w in message for w in ['bye', 'goodbye', 'see you']):
        return JsonResponse({'reply': random.choice([
            f"Goodbye, {name}! Have a great time ahead.",
            f"See you later, {name}! Just tap my icon whenever you need me.",
            "Take care! Catch you next time."
        ])})

    if any(w in message for w in ['hi', 'hello', 'hey']):
        return JsonResponse({'reply': random.choice([
            f"Hey {name}! I'm Orbi. What can I help you with in your {role.replace('_', ' ').title()} workspace?",
            f"Hello {name}! Orbi here—ask me about your tasks, projects, or team.",
            f"Hi {name}! Ready when you are. What would you like to check?"
        ])})

    if role == 'BUSINESS_OWNER':
        company = user.company
        if not company:
            return JsonResponse({'reply': 'No company is linked to your account yet.'})

        if 'department' in message:
            depts = Department.objects.filter(company=company)
            names = [d.name for d in depts[:10]]
            return JsonResponse({
                'reply': f"Your company has {depts.count()} departments: {', '.join(names) if names else 'None yet'}."
            })

        if any(w in message for w in ['staff', 'employee', 'manager', 'team']):
            managers = User.objects.filter(company=company, role='MANAGER').count()
            employees = User.objects.filter(company=company, role='EMPLOYEE').count()
            return JsonResponse({
                'reply': f"You have {managers + employees} total staff members: {managers} Managers and {employees} Employees."
            })

        if 'customer' in message:
            customers = User.objects.filter(role='CUSTOMER').filter(
                Q(company=company) | Q(company__isnull=True)
            ).count()
            return JsonResponse({'reply': f"There are {customers} registered customer accounts."})

        if any(w in message for w in ['project', 'task', 'summary', 'report']):
            p_count = Project.objects.filter(company=company).count()
            t_qs = Task.objects.filter(project__company=company)
            t_total = t_qs.count()
            t_done = t_qs.filter(status__in=['COMPLETED', 'DONE']).count()
            return JsonResponse({
                'reply': f"Company overview: {p_count} projects, {t_total} total tasks, and {t_done} completed tasks."
            })

        return JsonResponse({'reply': random.choice([
            "As Business Owner, you can ask me about your departments, staff, customers, projects, or tasks.",
            "Try asking me for a company summary, department list, staff count, or customer count.",
            "I didn't catch a workspace query there—ask me about departments, staff, projects, or reports."
        ])})

    elif role == 'MANAGER':
        dept = _resolve_manager_department(user)
        company = user.company
        if not dept:
            return JsonResponse({'reply': 'You are not assigned to a department yet.'})

        if any(w in message for w in ['team', 'employee', 'member', 'staff']):
            members = User.objects.filter(company=company, department=dept, role='EMPLOYEE', is_active=True)
            names = [m.get_full_name() or m.username for m in members[:10]]
            return JsonResponse({
                'reply': f"Your department ({dept.name}) has {members.count()} employees: {', '.join(names) if names else 'None yet'}."
            })

        if any(w in message for w in ['request', 'pending']):
            req_count = ProjectRequest.objects.filter(
                company=company,
                department=dept,
                status__in=['PENDING', 'UNDER_REVIEW', 'MORE_INFO']
            ).count()
            return JsonResponse({
                'reply': f"Department {dept.name} currently has {req_count} open project requests."
            })

        if any(w in message for w in ['project', 'task', 'summary', 'overdue']):
            p_qs = Project.objects.filter(company=company).filter(Q(department=dept) | Q(project_manager=user)).distinct()
            t_qs = Task.objects.filter(company=company).filter(Q(department=dept) | Q(project__in=p_qs)).distinct()
            t_done = t_qs.filter(status__in=['COMPLETED', 'DONE']).count()
            overdue = t_qs.filter(due_date__lt=timezone.now().date()).exclude(status='COMPLETED').count()
            return JsonResponse({
                'reply': f"Department {dept.name}: {p_qs.count()} projects, {t_qs.count()} tasks ({t_done} completed, {overdue} overdue)."
            })

        return JsonResponse({
            'reply': f"As Manager of {dept.name}, you can ask about your team members, department projects, tasks, or open requests."
        })

    elif role == 'EMPLOYEE':
        if any(w in message for w in ['task', 'work', 'todo', 'project', 'summary']):
            my_tasks = Task.objects.filter(assigned_to=user)
            total = my_tasks.count()
            done = my_tasks.filter(status__in=['COMPLETED', 'DONE']).count()
            pending = total - done
            return JsonResponse({
                'reply': f"You have {total} assigned tasks: {done} completed and {pending} pending."
            })

        if 'profile' in message or 'department' in message:
            dept_name = user.department.name if user.department else 'Unassigned'
            return JsonResponse({
                'reply': f"You are in the {dept_name} department. Designation: {user.designation or 'Not set'}."
            })

        return JsonResponse({
            'reply': "As an Employee, you can ask me about your assigned tasks, pending work, or your profile."
        })

    elif role == 'CUSTOMER':
        if any(w in message for w in ['project', 'order', 'status', 'summary']):
            my_projects = Project.objects.filter(customer=user)
            names = [p.title for p in my_projects[:5]]
            return JsonResponse({
                'reply': f"You have {my_projects.count()} projects: {', '.join(names) if names else 'None yet'}."
            })

        return JsonResponse({
            'reply': "As a Customer, you can ask me about your projects and account status."
        })

    return JsonResponse({'reply': 'I can only answer questions related to your assigned role.'})