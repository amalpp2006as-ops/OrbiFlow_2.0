# Standard Library
import json
from datetime import date
from decimal import Decimal, InvalidOperation

# Third-party Packages
import razorpay

# Django Imports
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Count
from django.db.models.functions import TruncMonth
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

# Local Application Imports
from organization.models import CustomerRelationship, Department
from notifications.models import Notification
from notifications.utils import send_notification_to_user

from .decorators import customer_required, employee_company_required
from .forms import ProjectRequestForm
from .models import (
    Project,
    ProjectRequest,
    ProjectRequestActivity,
    ProjectRequestAttachment,
    DepartmentWorkPackage,
    Task,
    TaskRevision,
    WorkSubmission,
    WorkSubmissionAttachment,
    ProjectCommercial,
    ProjectPaymentMilestone,
    ProjectDelivery,
    ProjectDeliveryDocument,
    RazorpayPayment,
)

from .utils import (
    validate_project_attachments,
    validate_work_submission_attachments,
)

# Razorpay Client
razorpay_client = razorpay.Client(
    auth=(
        settings.RAZORPAY_KEY_ID,
        settings.RAZORPAY_KEY_SECRET,
    )
)


def _get_manager_dept(user):
    if not user or not user.company:
        return user.department if user else None
    return user.department or Department.objects.filter(
        manager=user,
        company=user.company,
        is_active=True
    ).first()


@employee_company_required
def request_project(request):
    if request.method == 'POST':
        form = ProjectRequestForm(request.POST)
        uploaded_files = request.FILES.getlist('attachments')

        if form.is_valid():
            try:
                validate_project_attachments(uploaded_files)
            except ValidationError as error:
                messages.error(request, error.messages[0])
            else:
                with transaction.atomic():
                    project_request = form.save(commit=False)
                    project_request.company = request.user.company
                    project_request.requested_by = request.user

                    department = request.user.department
                    if department and department.company_id == request.user.company_id:
                        project_request.department = department

                    project_request.save()

                    for uploaded_file in uploaded_files:
                        ProjectRequestAttachment.objects.create(
                            project_request=project_request,
                            file=uploaded_file,
                            original_name=uploaded_file.name,
                            uploaded_by=request.user
                        )

                    ProjectRequestActivity.objects.create(
                        project_request=project_request,
                        performed_by=request.user,
                        action='SUBMITTED',
                        description='Project request submitted by employee.'
                    )

                messages.success(
                    request,
                    'Your project request has been submitted successfully.'
                )
                return redirect('projects:my-project-requests')
    else:
        form = ProjectRequestForm()

    return render(
        request,
        'projects/customer/request_project.html',
        {'form': form}
    )


@employee_company_required
def my_project_requests(request):
    project_requests = ProjectRequest.objects.filter(
        company=request.user.company,
        requested_by=request.user
    ).select_related(
        'department',
        'assigned_reviewer'
    )

    return render(
        request,
        'projects/customer/my_requests.html',
        {'project_requests': project_requests}
    )



@customer_required
def customer_request_project(request):
    company = request.user.company

    if not company or not company.is_active:
        messages.error(request, 'Your account is not connected to an active company.')
        return redirect('customer-dashboard')

    if request.method == 'POST':
        form = ProjectRequestForm(request.POST)
        uploaded_files = request.FILES.getlist('attachments')

        if form.is_valid():
            try:
                validate_project_attachments(uploaded_files)
            except ValidationError as error:
                messages.error(request, error.messages[0])
            else:
                with transaction.atomic():
                    project_request = form.save(commit=False)
                    project_request.company = company
                    project_request.requested_by = request.user
                    project_request.save()

                    for uploaded_file in uploaded_files:
                        ProjectRequestAttachment.objects.create(
                            project_request=project_request,
                            file=uploaded_file,
                            original_name=uploaded_file.name,
                            uploaded_by=request.user
                        )

                    ProjectRequestActivity.objects.create(
                        project_request=project_request,
                        performed_by=request.user,
                        action='SUBMITTED',
                        description='Project request submitted by customer.'
                    )

                owners = get_user_model().objects.filter(
                    company=company,
                    role='BUSINESS_OWNER',
                    is_active=True
                )

                for owner in owners:
                    notification = Notification.objects.create(
                        company=company,
                        recipient=owner,
                        sender=request.user,
                        title='New customer project request',
                        message=f'{request.user.username} submitted a new project request: "{project_request.title}".',
                        priority='IMPORTANT',
                        notification_type='PROJECT',
                        link='/project-management/owner/projects/'
                    )

                    send_notification_to_user(notification)

                messages.success(
                    request,
                    'Your project request has been submitted successfully.'
                )
                return redirect('projects:customer-project-requests')

    else:
        form = ProjectRequestForm()

    return render(
        request,
        'projects/customer/request_project.html',
        {'form': form}
    )

@customer_required
def customer_project_requests(request):
    project_requests = ProjectRequest.objects.filter(
        company=request.user.company,
        requested_by=request.user
    ).select_related('department', 'assigned_reviewer')

    return render(
        request,
        'projects/customer/my_requests.html',
        {'project_requests': project_requests}
    )

@customer_required
def customer_projects(request):

    # Get companies connected to this customer
    customer_company_ids = list(
        CustomerRelationship.objects.filter(
            customer=request.user
        ).values_list('company_id', flat=True)
    )

    if request.user.company_id and request.user.company_id not in customer_company_ids:
        customer_company_ids.append(request.user.company_id)

    # Official projects with real task progress
    projects = Project.objects.filter(
        customer=request.user,
        company_id__in=customer_company_ids
    ).select_related(
        'company',
        'department',
        'project_manager',
        'project_request',
        'commercial',
        'delivery'
    ).prefetch_related(
        'payment_milestones',
        'delivery__documents'
    ).annotate(
        total_tasks=Count('tasks', distinct=True),
        completed_tasks=Count(
            'tasks',
            filter=Q(tasks__status='COMPLETED'),
            distinct=True
        )
    ).order_by('-created_at')

    # Requests that have not yet become official projects
    project_requests = ProjectRequest.objects.filter(
        requested_by=request.user,
        company_id__in=customer_company_ids
    ).exclude(
        official_project__isnull=False
    ).select_related(
        'company',
        'department',
        'assigned_reviewer'
    ).prefetch_related(
        'activities__performed_by'
    ).order_by('-created_at')

    return render(
        request,
        'projects/customer/customer_projects.html',
        {
            'projects': projects,
            'project_requests': project_requests,
        }
    )

@login_required
def owner_projects_hub(request):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    User = get_user_model()
    company = request.user.company

    # ==========================================
    # PROJECT REQUESTS QUERYSET
    # ==========================================

    project_requests_qs = ProjectRequest.objects.filter(
        company=company
    ).select_related(
        'requested_by',
        'department'
    ).order_by('-created_at')


    # ==========================================
    # PROJECT REQUESTS COUNT
    # ==========================================

    pending_requests_count = project_requests_qs.filter(
        status__in=[
            'PENDING',
            'UNDER_REVIEW',
            'MORE_INFO'
        ]
    ).count()


    # ==========================================
    # PROJECT REQUESTS PAGINATION
    # ==========================================

    project_requests_paginator = Paginator(
        project_requests_qs,
        10
    )

    project_requests = project_requests_paginator.get_page(
        request.GET.get('request_page')
    )


    # ==========================================
    # OFFICIAL PROJECTS QUERYSET
    # ==========================================

    projects_qs = Project.objects.filter(
        company=company
    ).select_related(
        'customer',
        'department',
        'project_manager',
        'commercial'
    ).prefetch_related(
        'payment_milestones'
    ).order_by('-created_at')


    # ==========================================
    # OFFICIAL PROJECTS COUNTS
    # ==========================================

    total_projects_count = projects_qs.count()

    active_projects_count = projects_qs.filter(
        status__in=[
            'NOT_STARTED',
            'IN_PROGRESS'
        ]
    ).count()

    completed_projects_count = projects_qs.filter(
        status='COMPLETED'
    ).count()


    # ==========================================
    # OFFICIAL PROJECTS PAGINATION
    # ==========================================

    projects_paginator = Paginator(
        projects_qs,
        5
    )

    projects = projects_paginator.get_page(
        request.GET.get('project_page')
    )


    # ==========================================
    # NEXT PAYMENT IDENTIFICATION
    # ==========================================

    for project in projects:

        commercial = getattr(project, 'commercial', None)

        milestones = list(
            project.payment_milestones.all()
        )

        project.payment_milestones_list = milestones

        project.next_payment_request = None

        if commercial and commercial.quote_status == 'ACCEPTED':

            next_payment = next(
                (
                    payment for payment in milestones
                    if payment.status != 'VERIFIED'
                ),
                None
            )

            if next_payment and next_payment.status == 'PENDING':

                if (
                    next_payment.stage != 'FINAL'
                    or project.status == 'COMPLETED'
                ):
                    project.next_payment_request = next_payment


    # ==========================================
    # DEPARTMENTS
    # ==========================================

    departments = Department.objects.filter(
        company=company,
        is_active=True
    ).order_by('name')


    # ==========================================
    # MANAGERS
    # ==========================================

    managers = User.objects.filter(
        company=company,
        role='MANAGER',
        is_active=True
    ).order_by(
        'first_name',
        'username'
    )


    # ==========================================
    # CONTEXT
    # ==========================================

    context = {
        'project_requests': project_requests,
        'projects': projects,

        'departments': departments,
        'managers': managers,

        'pending_requests_count': pending_requests_count,
        'active_projects_count': active_projects_count,
        'completed_projects_count': completed_projects_count,
        'total_projects_count': total_projects_count,

        'status_choices': Project.STATUS_CHOICES,
        'priority_choices': ProjectRequest.PRIORITY_CHOICES,
    }

    return render(
        request,
        'projects/owner/owner_projects_hub.html',
        context
    )

@login_required
def review_project_request(request, request_id):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    User = get_user_model()
    company = request.user.company

    project_request = get_object_or_404(
        ProjectRequest.objects.select_related(
            'requested_by',
            'department',
            'assigned_reviewer'
        ),
        id=request_id,
        company=company
    )

    departments = Department.objects.filter(
        company=company,
        is_active=True
    ).order_by('name')

    managers = User.objects.filter(
        company=company,
        role='MANAGER',
        is_active=True
    ).order_by('first_name', 'username')

    if request.method == 'POST':
        action = request.POST.get('action')
        review_note = request.POST.get('review_note', '').strip()

        if action == 'convert':

            if Project.objects.filter(project_request=project_request).exists():
                messages.error(
                    request,
                    'This request has already been converted into an official project.'
                )
                return redirect('projects:owner-projects-hub')

            start_date = request.POST.get('start_date') or project_request.estimated_start_date
            deadline = request.POST.get('deadline') or project_request.expected_completion_date

            department = Department.objects.filter(
                company=company,
                dashboard_mode='product_project',
                is_active=True
            ).select_related('manager').first()

            if not department:
                messages.error(
                    request,
                    'Product & Project Management Department not found.'
                )
                return redirect(
                    'projects:review-project-request',
                    request_id=project_request.id
                )

            manager = department.manager

            if not manager or manager.role != 'MANAGER' or not manager.is_active:
                messages.error(
                    request,
                    'Please assign an active manager to the Product & Project Management Department.'
                )
                return redirect(
                    'projects:review-project-request',
                    request_id=project_request.id
                )

            with transaction.atomic():
                project = Project.objects.create(
                    company=company,
                    customer=project_request.requested_by if project_request.requested_by.role == 'CUSTOMER' else None,
                    project_request=project_request,
                    department=department,
                    title=project_request.title,
                    description=project_request.description,
                    project_manager=manager,
                    created_by=request.user,
                    status='NOT_STARTED',
                    priority=project_request.priority,
                    start_date=start_date or None,
                    deadline=deadline or None,
                )

                project_request.status = 'CONVERTED'
                project_request.assigned_reviewer = request.user
                project_request.review_note = review_note
                project_request.reviewed_at = timezone.now()
                project_request.save()

                ProjectRequestActivity.objects.create(
                    project_request=project_request,
                    performed_by=request.user,
                    action='Converted to Official Project',
                    description=review_note or 'Approved by Business Owner and converted to an official company project.'
                )

            if project_request.requested_by.role == 'CUSTOMER':
                notification = Notification.objects.create(
                    company=company,
                    recipient=project_request.requested_by,
                    sender=request.user,
                    title='Project request approved',
                    message=f'Your project request "{project_request.title}" has been converted into an official project.',
                    priority='IMPORTANT',
                    notification_type='PROJECT',
                    link='/project-management/customer/projects/'
                )

                send_notification_to_user(notification)

            notification = Notification.objects.create(
                company=company,
                recipient=manager,
                sender=request.user,
                title='New project assigned',
                message=f'You have been assigned as project manager for "{project.title}".',
                priority='IMPORTANT',
                notification_type='PROJECT',
                link='/project-management/manager/projects/'
            )

            send_notification_to_user(notification)

            messages.success(
                request,
                f'"{project_request.title}" is now an official company project.'
            )
            return redirect('projects:owner-projects-hub')

        elif action in ['APPROVED', 'UNDER_REVIEW', 'MORE_INFO', 'REJECTED']:

            project_request.status = action
            project_request.assigned_reviewer = request.user
            project_request.review_note = review_note
            project_request.reviewed_at = timezone.now()
            project_request.save()

            ProjectRequestActivity.objects.create(
                project_request=project_request,
                performed_by=request.user,
                action=f'Status Updated to {project_request.get_status_display()}',
                description=review_note or f'Status changed to {project_request.get_status_display()}.'
            )

            if project_request.requested_by.role == 'CUSTOMER':
                notification = Notification.objects.create(
                    company=company,
                    recipient=project_request.requested_by,
                    sender=request.user,
                    title=f'Project request {project_request.get_status_display()}',
                    message=review_note or f'Your project request "{project_request.title}" is now {project_request.get_status_display()}.',
                    priority='IMPORTANT',
                    notification_type='PROJECT',
                    link='/project-management/customer/projects/'
                )

                send_notification_to_user(notification)

            messages.success(
                request,
                f'"{project_request.title}" status updated successfully.'
            )

            if action == 'APPROVED':
                return redirect('projects:owner-projects-hub')

            return redirect(
                'projects:review-project-request',
                request_id=project_request.id
            )

    return render(
        request,
        'projects/owner/review_project_request.html',
        {
            'project_request': project_request,
            'attachments': project_request.attachments.all(),
            'activities': project_request.activities.select_related('performed_by').all(),
            'departments': departments,
            'managers': managers,
        }
    )

@login_required
@require_POST
def update_project_status(request, project_id):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    project = get_object_or_404(
        Project,
        id=project_id,
        company=request.user.company
    )

    new_status = request.POST.get('status')
    valid_statuses = [choice[0] for choice in Project.STATUS_CHOICES]

    if new_status in valid_statuses:
        old_status = project.status

        if old_status != new_status:
            project.status = new_status
            project.save(update_fields=['status', 'updated_at'])

            if project.customer:
                notification = Notification.objects.create(
                    company=project.company,
                    recipient=project.customer,
                    sender=request.user,
                    title='Project status updated',
                    message=f'The status of your project "{project.title}" has been changed to {project.get_status_display()}.',
                    priority='IMPORTANT',
                    notification_type='PROJECT',
                    link='/project-management/customer/projects/'
                )

                send_notification_to_user(notification)

        messages.success(
            request,
            f'"{project.title}" status updated to {project.get_status_display()}.'
        )

    return redirect('projects:owner-projects-hub')

@login_required
@require_POST
def create_official_project(request):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    User = get_user_model()
    company = request.user.company

    title = request.POST.get('title', '').strip()
    description = request.POST.get('description', '').strip()
    department_id = request.POST.get('department')
    manager_id = request.POST.get('project_manager')
    priority = request.POST.get('priority', 'MEDIUM')
    start_date = request.POST.get('start_date') or None
    deadline = request.POST.get('deadline') or None

    if not title or not description:
        messages.error(request, 'Project title and description are required.')
        return redirect('projects:owner-projects-hub')

    department = Department.objects.filter(id=department_id, company=company).first() if department_id else None
    manager = User.objects.filter(id=manager_id, company=company, role='MANAGER').first() if manager_id else None

    Project.objects.create(
        company=company,
        department=department,
        title=title,
        description=description,
        project_manager=manager,
        created_by=request.user,
        priority=priority,
        start_date=start_date,
        deadline=deadline,
    )

    messages.success(request, f'Project "{title}" created successfully.')
    return redirect('projects:owner-projects-hub')


@login_required
def owner_tasks_board(request):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    User = get_user_model()
    company = request.user.company

    tasks = Task.objects.filter(
        company=company
    ).select_related('project', 'department', 'assigned_to').order_by('-created_at')

    selected_project = request.GET.get('project')
    selected_status = request.GET.get('status')

    if selected_project:
        tasks = tasks.filter(project_id=selected_project)
    if selected_status:
        tasks = tasks.filter(status=selected_status)

    projects = Project.objects.filter(company=company).order_by('title')
    departments = Department.objects.filter(company=company, is_active=True).order_by('name')
    staff = User.objects.filter(
        company=company,
        role__in=['MANAGER', 'EMPLOYEE'],
        is_active=True
    ).order_by('first_name', 'username')

    all_company_tasks = Task.objects.filter(company=company)

    return render(request, 'projects/owner/owner_tasks_board.html', {
        'tasks': tasks,
        'projects': projects,
        'departments': departments,
        'staff': staff,
        'selected_project': selected_project,
        'selected_status': selected_status,
        'status_choices': Task.STATUS_CHOICES,
        'priority_choices': ProjectRequest.PRIORITY_CHOICES,
        'todo_count': all_company_tasks.filter(status='TODO').count(),
        'in_progress_count': all_company_tasks.filter(status='IN_PROGRESS').count(),
        'in_review_count': all_company_tasks.filter(status='IN_REVIEW').count(),
        'completed_count': all_company_tasks.filter(status='COMPLETED').count(),
    })


@login_required
@require_POST
def create_task(request):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    User = get_user_model()
    company = request.user.company

    title = request.POST.get('title', '').strip()
    description = request.POST.get('description', '').strip()
    project_id = request.POST.get('project')
    department_id = request.POST.get('department')
    assigned_to_id = request.POST.get('assigned_to')
    priority = request.POST.get('priority', 'MEDIUM')
    due_date = request.POST.get('due_date') or None

    if not title or not project_id:
        messages.error(request, 'Task title and project are required.')
        return redirect('projects:owner-tasks-board')

    project = get_object_or_404(Project, id=project_id, company=company)
    department = Department.objects.filter(id=department_id, company=company).first() if department_id else project.department
    assignee = User.objects.filter(id=assigned_to_id, company=company, role__in=['MANAGER', 'EMPLOYEE']).first() if assigned_to_id else None

    task = Task.objects.create(
        company=company,
        project=project,
        department=department,
        title=title,
        description=description,
        assigned_to=assignee,
        created_by=request.user,
        priority=priority,
        due_date=due_date,
    )

    if assignee:
        notification = Notification.objects.create(
            company=company,
            recipient=assignee,
            sender=request.user,
            title='New task assigned',
            message=f'You have been assigned a new task: "{task.title}".',
            priority='IMPORTANT',
            notification_type='TASK',
            link='/project-management/employee/tasks/'
        )

        send_notification_to_user(notification)

    messages.success(request, f'Task "{title}" created.')
    return redirect('projects:owner-tasks-board')


@login_required
@require_POST
def update_task_status(request, task_id):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    task = get_object_or_404(
        Task,
        id=task_id,
        company=request.user.company
    )

    new_status = request.POST.get('status')
    valid_statuses = [choice[0] for choice in Task.STATUS_CHOICES]

    if new_status in valid_statuses:
        task.status = new_status
        task.save(update_fields=['status', 'updated_at'])

        if task.assigned_to:
            notification = Notification.objects.create(
                company=task.company,
                recipient=task.assigned_to,
                sender=request.user,
                title='Task status updated',
                message=f'The status of your task "{task.title}" has been changed to {task.get_status_display()}.',
                priority='GENERAL',
                notification_type='TASK',
                link='/project-management/employee/tasks/'
            )

            send_notification_to_user(notification)

        messages.success(
            request,
            f'Task "{task.title}" moved to {task.get_status_display()}.'
        )

    return redirect(
        request.META.get('HTTP_REFERER') or 'projects:owner-tasks-board'
    )

@login_required
@require_POST
def delete_task(request, task_id):
    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    task = get_object_or_404(Task, id=task_id, company=request.user.company)
    title = task.title
    task.delete()
    messages.success(request, f'Task "{title}" deleted.')
    return redirect('projects:owner-tasks-board')


@login_required
@require_POST
def manager_review_request(request, request_id):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    dept = _get_manager_dept(request.user)
    req_qs = ProjectRequest.objects.filter(company=request.user.company)
    if dept:
        req_qs = req_qs.filter(Q(department=dept) | Q(department__isnull=True))

    project_request = get_object_or_404(req_qs, id=request_id)

    new_status = request.POST.get('status')
    note = request.POST.get('review_note', '').strip()
    valid_statuses = ['UNDER_REVIEW', 'MORE_INFO', 'APPROVED', 'REJECTED']

    if new_status in valid_statuses:
        project_request.status = new_status
        project_request.assigned_reviewer = request.user
        project_request.reviewed_at = timezone.now()
        if note:
            project_request.review_note = note
        if dept and not project_request.department:
            project_request.department = dept
        project_request.save()

        ProjectRequestActivity.objects.create(
            project_request=project_request,
            performed_by=request.user,
            action=f'Status set to {project_request.get_status_display()}',
            description=note or f'Updated by {request.user.get_full_name() or request.user.username}.'
        )
        messages.success(request, f'Request "{project_request.title}" updated to {project_request.get_status_display()}.')

    return redirect('manager-dashboard')


@login_required
@require_POST
def manager_convert_request(request, request_id):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    company = request.user.company
    if not company:
        messages.error(request, 'No company is associated with your account.')
        return redirect('manager-dashboard')

    dept = _get_manager_dept(request.user)
    req_qs = ProjectRequest.objects.filter(company=company)
    if dept:
        req_qs = req_qs.filter(Q(department=dept) | Q(department__isnull=True))

    project_request = get_object_or_404(req_qs, id=request_id)

    if project_request.status != 'APPROVED':
        messages.error(request, 'Only approved requests can be converted into projects.')
        return redirect('manager-dashboard')

    if Project.objects.filter(project_request=project_request).exists():
        messages.info(request, f'"{project_request.title}" is already converted into an official project.')
        return redirect('manager-dashboard')

    target_dept = project_request.department or dept
    note = request.POST.get('review_note', '').strip()

    with transaction.atomic():
        Project.objects.create(
            company=company,
            customer=project_request.requested_by if project_request.requested_by.role == 'CUSTOMER' else None,
            project_request=project_request,
            department=target_dept,
            title=project_request.title,
            description=project_request.description,
            project_manager=request.user,
            created_by=request.user,
            status='NOT_STARTED',
            priority=project_request.priority,
            start_date=project_request.estimated_start_date,
            deadline=project_request.expected_completion_date,
        )

        project_request.status = 'CONVERTED'
        project_request.assigned_reviewer = request.user
        project_request.reviewed_at = timezone.now()
        if target_dept and not project_request.department:
            project_request.department = target_dept
        if note:
            project_request.review_note = note
        project_request.save()

        ProjectRequestActivity.objects.create(
            project_request=project_request,
            performed_by=request.user,
            action='Converted to Official Project',
            description=note or f'Approved and converted to project by {request.user.get_full_name() or request.user.username}.'
        )

    messages.success(request, f'"{project_request.title}" converted into a department project.')
    return redirect('manager-dashboard')


@login_required
@require_POST
def manager_update_project_status(request, project_id):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    dept = _get_manager_dept(request.user)

    # Only Product & Project Manager can update overall project status
    if not dept or dept.dashboard_mode != 'product_project':
        messages.error(
            request,
            'Only the Product & Project Manager can update overall project status.'
        )
        return redirect('manager-dashboard')

    project = get_object_or_404(
        Project,
        id=project_id,
        company=request.user.company
    )

    new_status = request.POST.get('status')
    valid_statuses = [
        choice[0] for choice in Project.STATUS_CHOICES
    ]

    if new_status in valid_statuses:
        project.status = new_status
        project.save(update_fields=['status', 'updated_at'])

        messages.success(
            request,
            f'Project "{project.title}" marked as {project.get_status_display()}.'
        )
    else:
        messages.error(request, 'Invalid project status.')

    return redirect('manager-dashboard')

@login_required
@require_POST
def manager_create_task(request):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    dept = _get_manager_dept(request.user)
    title = request.POST.get('title', '').strip()
    description = request.POST.get('description', '').strip()
    project_id = request.POST.get('project')
    assigned_to_id = request.POST.get('assigned_to')
    priority = request.POST.get('priority', 'MEDIUM')
    due_date = request.POST.get('due_date') or None

    if not title or not project_id:
        messages.error(request, 'Task title and project are required.')
        return redirect('projects:manager-tasks')

    projects_qs = Project.objects.filter(company=request.user.company)
    if dept:
        projects_qs = projects_qs.filter(Q(department=dept) | Q(project_manager=request.user)).distinct()

    project = get_object_or_404(projects_qs, id=project_id)
    User = get_user_model()
    assignee = None
    if assigned_to_id:
        assignee_qs = User.objects.filter(
            id=assigned_to_id,
            company=request.user.company,
            role__in=['MANAGER', 'EMPLOYEE'],
            is_active=True
        )
        if dept:
            assignee_qs = assignee_qs.filter(department=dept)
        assignee = assignee_qs.first()

    task = Task.objects.create(
        company=request.user.company,
        project=project,
        department=dept or project.department,
        title=title,
        description=description,
        assigned_to=assignee,
        created_by=request.user,
        status='TODO',
        priority=priority if priority in dict(ProjectRequest.PRIORITY_CHOICES) else 'MEDIUM',
        due_date=due_date
    )

    if assignee:
        notification = Notification.objects.create(
            company=task.company,
            recipient=assignee,
            sender=request.user,
            title='New task assigned',
            message=f'You have been assigned a new task: "{task.title}".',
            priority='IMPORTANT',
            notification_type='TASK',
            link='/project-management/employee/tasks/'
        )

        send_notification_to_user(notification)
    messages.success(request, f'Task "{title}" created.')
    return redirect('projects:manager-tasks')


@login_required
@require_POST
def manager_update_task_status(request, task_id):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    dept = _get_manager_dept(request.user)
    tasks_qs = Task.objects.filter(company=request.user.company)

    if dept:
        tasks_qs = tasks_qs.filter(
            Q(department=dept) |
            Q(project__department=dept) |
            Q(project__project_manager=request.user)
        ).distinct()

    task = get_object_or_404(tasks_qs, id=task_id)
    new_status = request.POST.get('status')
    valid_statuses = [choice[0] for choice in Task.STATUS_CHOICES]

    if new_status in valid_statuses:
        task.status = new_status
        task.save(update_fields=['status', 'updated_at'])

        if task.assigned_to:
            notification = Notification.objects.create(
                company=task.company,
                recipient=task.assigned_to,
                sender=request.user,
                title='Task status updated',
                message=f'The status of your task "{task.title}" has been changed to {task.get_status_display()}.',
                priority='GENERAL',
                notification_type='TASK',
                link='/project-management/employee/tasks/'
            )

            send_notification_to_user(notification)

        messages.success(
            request,
            f'Task "{task.title}" moved to {task.get_status_display()}.'
        )

    return redirect('manager-dashboard')

@login_required
@require_POST
def manager_create_project(request):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    company = request.user.company
    if not company:
        messages.error(request, 'No company is associated with your account.')
        return redirect('manager-dashboard')

    department_id = request.POST.get('department')

    department = Department.objects.filter(
        id=department_id,
        company=company,
        is_active=True
    ).first()

    if not department:
        messages.error(request, 'Please select a valid department.')
        return redirect('projects:manager-projects')

    title = request.POST.get('title', '').strip()
    description = request.POST.get('description', '').strip()
    priority = request.POST.get('priority', 'MEDIUM')
    status = request.POST.get('status', 'NOT_STARTED')
    start_date = request.POST.get('start_date') or None
    deadline = request.POST.get('deadline') or None

    if not title:
        messages.error(request, 'Project title is required.')
        return redirect('projects:manager-projects')

    valid_priorities = dict(ProjectRequest.PRIORITY_CHOICES)
    valid_statuses = dict(Project.STATUS_CHOICES)

    Project.objects.create(
        company=company,
        department=department,
        title=title,
        description=description or f'Department roadmap/project for {department.name}.',
        project_manager=request.user,
        created_by=request.user,
        status=status if status in valid_statuses else 'NOT_STARTED',
        priority=priority if priority in valid_priorities else 'MEDIUM',
        start_date=start_date,
        deadline=deadline,
    )

    messages.success(request, f'Project "{title}" created for the selected department.')
    return redirect('projects:manager-projects')

@login_required
@require_POST
def manager_create_work_package(request):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    company = request.user.company
    dept = _get_manager_dept(request.user)

    if not company or not dept or dept.dashboard_mode != 'product_project':
        messages.error(request, 'You are not authorised to allocate work packages.')
        return redirect('dashboard-redirect')

    project_id = request.POST.get('project')
    department_id = request.POST.get('department')

    title = request.POST.get('title', '').strip()
    description = request.POST.get('description', '').strip()
    deliverables = request.POST.get('deliverables', '').strip()

    start_date_input = request.POST.get('start_date') or ''
    deadline_input = request.POST.get('deadline') or ''

    if not title:
        messages.error(request, 'Work package title is required.')
        return redirect('projects:manager-projects')

    project = Project.objects.filter(
        company=company
    ).filter(
        Q(department=dept) | Q(project_manager=request.user)
    ).filter(
        id=project_id
    ).first()

    if not project:
        messages.error(request, 'Please select a valid project.')
        return redirect('projects:manager-projects')

    target_department = Department.objects.filter(
        id=department_id,
        company=company,
        is_active=True
    ).exclude(
        id=dept.id
    ).select_related('manager').first()

    if not target_department:
        messages.error(request, 'Please select a valid target department.')
        return redirect('projects:manager-projects')

    try:
        start_date = date.fromisoformat(start_date_input) if start_date_input else None
        deadline = date.fromisoformat(deadline_input) if deadline_input else None
    except ValueError:
        messages.error(request, 'Please enter valid dates.')
        return redirect('projects:manager-projects')

    if start_date and deadline and deadline < start_date:
        messages.error(request, 'Deadline cannot be before the start date.')
        return redirect('projects:manager-projects')

    work_package = DepartmentWorkPackage.objects.create(
        project=project,
        department=target_department,
        title=title,
        description=description,
        deliverables=deliverables,
        start_date=start_date,
        deadline=deadline,
        created_by=request.user,
    )

    target_manager = target_department.manager

    if target_manager and target_manager.is_active:
        notification = Notification.objects.create(
            company=company,
            recipient=target_manager,
            sender=request.user,
            title='New work package allocated',
            message=f'A new work package "{work_package.title}" has been allocated to your department for project "{project.title}".',
            priority='IMPORTANT',
            notification_type='PROJECT',
            link='/project-management/manager/projects/'
        )

        send_notification_to_user(notification)

    messages.success(
        request,
        f'Work package "{title}" allocated to {target_department.name}.'
    )

    return redirect('projects:manager-projects')

@login_required
def manager_projects(request):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    company = request.user.company
    dept = _get_manager_dept(request.user)

    if not company:
        messages.error(request, 'No company is associated with your account.')
        return redirect('manager-dashboard')

    is_project_manager = (
        dept is not None and
        dept.dashboard_mode == 'product_project'
    )

    departments = Department.objects.filter(
        company=company,
        is_active=True
    ).order_by('name')

    projects = Project.objects.filter(company=company)

    if dept:
        if is_project_manager:
            # Project Manager can see all company projects.
            work_packages = DepartmentWorkPackage.objects.filter(
                project__in=projects
            )

        else:
            # Department Manager sees only projects assigned to their department.
            work_packages = DepartmentWorkPackage.objects.filter(
                project__company=company,
                department=dept
            )

            projects = projects.filter(
                Q(department=dept) |
                Q(id__in=work_packages.values('project_id'))
            ).distinct()

    else:
        projects = projects.filter(project_manager=request.user)

        work_packages = DepartmentWorkPackage.objects.none()

    work_packages = work_packages.select_related(
        'project',
        'department',
        'created_by'
    ).order_by('-created_at')

    today = timezone.now().date()

    context = {
        'department': dept,
        'departments': departments,
        'projects': projects,
        'work_packages': work_packages,
        'is_project_manager': is_project_manager,

        'total_projects': projects.count(),

        'active_projects': projects.filter(
            status='IN_PROGRESS'
        ).count(),

        'completed_projects': projects.filter(
            status='COMPLETED'
        ).count(),

        'overdue_projects': projects.filter(
            deadline__lt=today
        ).exclude(
            status__in=['COMPLETED', 'CANCELLED']
        ).count(),
    }

    return render(
        request,
        'projects/manager/manager_projects.html',
        context
    )

@login_required
def manager_project_details(request, project_id):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    company = request.user.company
    dept = _get_manager_dept(request.user)

    if not company:
        messages.error(request, 'No company is associated with your account.')
        return redirect('manager-dashboard')

    is_project_manager = (
        dept is not None and
        dept.dashboard_mode == 'product_project'
    )

    projects = Project.objects.filter(company=company)

    if dept:
        if not is_project_manager:
            department_packages = DepartmentWorkPackage.objects.filter(
                project__company=company,
                department=dept
            )

            projects = projects.filter(
                Q(department=dept) |
                Q(id__in=department_packages.values('project_id'))
            ).distinct()
    else:
        projects = projects.filter(project_manager=request.user)

    project = get_object_or_404(
        projects.select_related(
            'customer',
            'department',
            'project_manager',
            'created_by',
            'project_request'
        ),
        id=project_id
    )

    project_request = project.project_request

    work_packages = project.work_packages.select_related(
        'department',
        'created_by'
    )

    tasks = project.tasks.select_related(
        'department',
        'assigned_to',
        'created_by'
    )

    if not is_project_manager and dept:
        work_packages = work_packages.filter(department=dept)
        tasks = tasks.filter(department=dept)

    context = {
        'project': project,

        # Only Product & Project Manager can view customer request details.
        'project_request': project_request if is_project_manager else None,

        'attachments': (
            project_request.attachments.all()
            if project_request and is_project_manager else []
        ),

        'activities': (
            project_request.activities.select_related('performed_by')
            if project_request and is_project_manager else []
        ),

        'work_packages': work_packages,
        'tasks': tasks,
        'is_project_manager': is_project_manager,
    }

    return render(
        request,
        'projects/manager/project_details.html',
        context
    )

@login_required
def employee_tasks(request):
    if request.user.role != 'EMPLOYEE':
        return redirect('dashboard-redirect')

    user = request.user

    if not user.company:
        messages.error(request, 'No company is associated with your account.')
        return redirect('employee-dashboard')

    tasks = Task.objects.filter(
        company=user.company,
        assigned_to=user
    ).select_related(
        'project',
        'department',
        'created_by'
    ).order_by('-created_at')

    context = {
        'tasks': tasks,
        'department': user.department,
        'total_tasks': tasks.count(),
        'pending_tasks': tasks.filter(status='TODO').count(),
        'in_progress_tasks': tasks.filter(status='IN_PROGRESS').count(),
        'completed_tasks': tasks.filter(status='COMPLETED').count(),
    }

    return render(
        request,
        'projects/employee/employee_tasks.html',
        context
    )

@login_required
def employee_projects(request):
    if request.user.role != 'EMPLOYEE':
        return redirect('dashboard-redirect')

    user = request.user

    if not user.company:
        messages.error(request, 'No company is associated with your account.')
        return redirect('employee-dashboard')

    projects = Project.objects.filter(
        company=user.company,
        department=user.department
    ).select_related(
        'department',
        'project_manager'
    ).prefetch_related('tasks')

    context = {
        'projects': projects,
        'department': user.department,
    }

    return render(
        request,
        'projects/employee/employee_projects.html',
        context
    )

@login_required
def manager_tasks(request):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    company = request.user.company
    dept = _get_manager_dept(request.user)

    if not company:
        messages.error(request, 'No company is associated with your account.')
        return redirect('manager-dashboard')

    User = get_user_model()

    # Department projects
    projects = Project.objects.filter(company=company)

    if dept:
        projects = projects.filter(
            Q(department=dept) | Q(project_manager=request.user)
        ).distinct()
    else:
        projects = projects.filter(project_manager=request.user)

    # Department tasks
    tasks = Task.objects.filter(company=company)

    if dept:
        tasks = tasks.filter(
            Q(department=dept) |
            Q(project__department=dept) |
            Q(project__project_manager=request.user)
        ).distinct()
    else:
        tasks = tasks.filter(
            Q(created_by=request.user) |
            Q(project__project_manager=request.user)
        ).distinct()

    # Filters
    selected_status = request.GET.get('status', '')
    selected_project = request.GET.get('project', '')

    valid_statuses = dict(Task.STATUS_CHOICES)

    if selected_status in valid_statuses:
        tasks = tasks.filter(status=selected_status)

    if selected_project.isdigit():
        tasks = tasks.filter(project_id=selected_project)

    all_tasks = Task.objects.filter(company=company)

    if dept:
        all_tasks = all_tasks.filter(
            Q(department=dept) |
            Q(project__department=dept) |
            Q(project__project_manager=request.user)
        ).distinct()
    else:
        all_tasks = all_tasks.filter(
            Q(created_by=request.user) |
            Q(project__project_manager=request.user)
        ).distinct()

    employees = User.objects.filter(
        company=company,
        department=dept,
        role='EMPLOYEE',
        is_active=True
    ).order_by('first_name', 'username')

    context = {
        'department': dept,
        'tasks': tasks.select_related(
            'project', 'assigned_to', 'created_by'
        ).order_by('due_date', '-created_at'),

        'projects': projects.order_by('title'),
        'employees': employees,

        'selected_status': selected_status,
        'selected_project': selected_project,

        'status_choices': Task.STATUS_CHOICES,
        'priority_choices': ProjectRequest.PRIORITY_CHOICES,

        'total_tasks': all_tasks.count(),
        'todo_count': all_tasks.filter(status='TODO').count(),
        'in_progress_count': all_tasks.filter(status='IN_PROGRESS').count(),
        'in_review_count': all_tasks.filter(status='IN_REVIEW').count(),
        'completed_count': all_tasks.filter(status='COMPLETED').count(),
    }

    return render(
        request,
        'projects/manager/manager_tasks.html',
        context
    )

@login_required
def manager_task_reviews(request):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    company = request.user.company
    dept = _get_manager_dept(request.user)

    revisions = TaskRevision.objects.filter(
        task__company=company
    )

    if dept:
        revisions = revisions.filter(
            Q(task__department=dept) |
            Q(task__project__department=dept) |
            Q(task__project__project_manager=request.user)
        ).distinct()
    else:
        revisions = revisions.filter(
            Q(task__created_by=request.user) |
            Q(task__project__project_manager=request.user)
        ).distinct()

    revisions = revisions.select_related(
        'task',
        'task__project',
        'task__assigned_to',
        'requested_by'
    ).order_by('-requested_at')

    submissions = WorkSubmission.objects.filter(
        task__company=company
    )

    if dept:
        submissions = submissions.filter(
            Q(task__department=dept) |
            Q(task__project__department=dept) |
            Q(task__project__project_manager=request.user)
        ).distinct()
    else:
        submissions = submissions.filter(
            Q(task__created_by=request.user) |
            Q(task__project__project_manager=request.user)
        ).distinct()

    submissions = submissions.select_related(
        'task',
        'task__project',
        'submitted_by',
        'reviewed_by'
    ).prefetch_related('attachments').order_by('-submitted_at')


    context = {
        'revisions': revisions,
        'submissions': submissions,
        'submission_pending_count': submissions.filter(status='PENDING').count(),
        'submission_approved_count': submissions.filter(status='APPROVED').count(),
        'submission_changes_count': submissions.filter(status='CHANGES_REQUESTED').count(),
        'pending_count': revisions.filter(status='PENDING').count(),
        'resubmitted_count': revisions.filter(status='RESUBMITTED').count(),
        'approved_count': revisions.filter(status='APPROVED').count(),
    }

    return render(
        request,
        'projects/manager/manager_task_reviews.html',
        context
    )


@login_required
@require_POST
def manager_request_changes(request, task_id):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    company = request.user.company
    dept = _get_manager_dept(request.user)

    tasks = Task.objects.filter(company=company)

    if dept:
        tasks = tasks.filter(
            Q(department=dept) |
            Q(project__department=dept) |
            Q(project__project_manager=request.user)
        ).distinct()
    else:
        tasks = tasks.filter(
            Q(created_by=request.user) |
            Q(project__project_manager=request.user)
        ).distinct()

    task = get_object_or_404(tasks, id=task_id)

    if not task.assigned_to:
        messages.error(request, 'This task has no assigned employee.')
        return redirect('projects:manager-tasks')

    feedback = request.POST.get('feedback', '').strip()

    if not feedback:
        messages.error(request, 'Please enter the changes required.')
        return redirect('projects:manager-tasks')

    TaskRevision.objects.create(
        task=task,
        requested_by=request.user,
        feedback=feedback,
        status='PENDING'
    )

    task.status = 'IN_PROGRESS'
    task.save(update_fields=['status', 'updated_at'])

    notification = Notification.objects.create(
        company=company,
        recipient=task.assigned_to,
        sender=request.user,
        title='Changes requested on your task',
        message=f'Your task "{task.title}" needs changes. Feedback: {feedback}',
        priority='IMPORTANT',
        notification_type='REVISION',
        link='/project-management/employee/rework-requests/'
    )

    send_notification_to_user(notification)

    messages.success(request, f'Changes requested for "{task.title}".')

    return redirect('projects:manager-task-reviews')


@login_required
def employee_rework_requests(request):
    if request.user.role != 'EMPLOYEE':
        return redirect('dashboard-redirect')

    revisions = TaskRevision.objects.filter(
        task__company=request.user.company,
        task__assigned_to=request.user
    ).select_related(
        'task',
        'task__project',
        'requested_by'
    ).order_by('-requested_at')

    context = {
        'revisions': revisions,
        'pending_count': revisions.filter(status='PENDING').count(),
        'resubmitted_count': revisions.filter(status='RESUBMITTED').count(),
        'approved_count': revisions.filter(status='APPROVED').count(),
    }

    return render(
        request,
        'projects/employee/employee_rework_requests.html',
        context
    )


@login_required
@require_POST
def employee_resubmit_revision(request, revision_id):
    if request.user.role != 'EMPLOYEE':
        return redirect('dashboard-redirect')

    revision = get_object_or_404(
        TaskRevision,
        id=revision_id,
        task__company=request.user.company,
        task__assigned_to=request.user,
        status='PENDING'
    )

    response = request.POST.get('employee_response', '').strip()

    if not response:
        messages.error(request, 'Please describe the corrections you made.')
        return redirect('projects:employee-rework-requests')

    revision.employee_response = response
    revision.status = 'RESUBMITTED'
    revision.resubmitted_at = timezone.now()
    revision.save(update_fields=[
        'employee_response',
        'status',
        'resubmitted_at'
    ])

    revision.task.status = 'IN_REVIEW'
    revision.task.save(update_fields=['status', 'updated_at'])

    if revision.requested_by:
        notification = Notification.objects.create(
            company=revision.task.company,
            recipient=revision.requested_by,
            sender=request.user,
            title='Task revision resubmitted',
            message=f'{request.user.username} has resubmitted the corrected work for "{revision.task.title}".',
            priority='IMPORTANT',
            notification_type='REVISION',
            link='/project-management/manager/task-reviews/'
        )

        send_notification_to_user(notification)

    messages.success(
        request,
        'Your corrected work has been resubmitted for review.'
    )

    return redirect('projects:employee-rework-requests')


@login_required
@require_POST
def manager_approve_revision(request, revision_id):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    dept = _get_manager_dept(request.user)

    revisions = TaskRevision.objects.filter(
        task__company=request.user.company,
        status='RESUBMITTED'
    )

    if dept:
        revisions = revisions.filter(
            Q(task__department=dept) |
            Q(task__project__department=dept) |
            Q(task__project__project_manager=request.user)
        ).distinct()
    else:
        revisions = revisions.filter(
            Q(task__created_by=request.user) |
            Q(task__project__project_manager=request.user)
        ).distinct()

    revision = get_object_or_404(revisions, id=revision_id)

    revision.status = 'APPROVED'
    revision.reviewed_at = timezone.now()
    revision.save(update_fields=['status', 'reviewed_at'])

    task = revision.task
    task.status = 'COMPLETED'
    task.save(update_fields=['status', 'updated_at'])

    if task.assigned_to:
        notification = Notification.objects.create(
            company=task.company,
            recipient=task.assigned_to,
            sender=request.user,
            title='Revised work approved',
            message=f'Your revised work for "{task.title}" has been approved.',
            priority='IMPORTANT',
            notification_type='REVISION',
            link='/project-management/employee/tasks/'
        )

        send_notification_to_user(notification)

    messages.success(request, f'Task "{task.title}" has been approved.')

    return redirect('projects:manager-task-reviews')
    
    @login_required
    def employee_rework_requests(request):
        if request.user.role != 'EMPLOYEE':
            return redirect('dashboard-redirect')

        revisions = TaskRevision.objects.filter(
            task__company=request.user.company,
            task__assigned_to=request.user
        ).select_related(
            'task',
            'task__project',
            'requested_by'
        ).order_by('-requested_at')

        context = {
            'revisions': revisions,
            'pending_count': revisions.filter(status='PENDING').count(),
            'resubmitted_count': revisions.filter(status='RESUBMITTED').count(),
            'approved_count': revisions.filter(status='APPROVED').count(),
        }

        return render(
            request,
            'projects/employee/employee_rework_requests.html',
            context
        )


    revision = get_object_or_404(
        TaskRevision,
        id=revision_id,
        task__company=request.user.company,
        task__assigned_to=request.user,
        status='PENDING'
    )

    response = request.POST.get('employee_response', '').strip()

    if not response:
        messages.error(request, 'Please describe the corrections you made.')
        return redirect('projects:employee-rework-requests')

    revision.employee_response = response
    revision.status = 'RESUBMITTED'
    revision.resubmitted_at = timezone.now()
    revision.save(update_fields=[
        'employee_response',
        'status',
        'resubmitted_at'
    ])

    revision.task.status = 'IN_REVIEW'
    revision.task.save(update_fields=['status', 'updated_at'])

    notification = Notification.objects.create(
        company=revision.task.company,
        recipient=revision.requested_by,
        sender=request.user,
        title='Task revision resubmitted',
        message=f'{request.user.username} has resubmitted the corrected work for "{revision.task.title}".',
        priority='IMPORTANT',
        notification_type='REVISION',
        link='/project-management/manager/task-reviews/'
    )

    send_notification_to_user(notification)

    messages.success(
        request,
        'Your corrected work has been resubmitted for review.'
    )

    return redirect('projects:employee-rework-requests')

@login_required
@require_POST
def manager_approve_revision(request, revision_id):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    dept = _get_manager_dept(request.user)

    revisions = TaskRevision.objects.filter(
        task__company=request.user.company,
        status='RESUBMITTED'
    )

    if dept:
        revisions = revisions.filter(
            Q(task__department=dept) |
            Q(task__project__department=dept) |
            Q(task__project__project_manager=request.user)
        ).distinct()
    else:
        revisions = revisions.filter(
            Q(task__created_by=request.user) |
            Q(task__project__project_manager=request.user)
        ).distinct()

    revision = get_object_or_404(revisions, id=revision_id)

    revision.status = 'APPROVED'
    revision.reviewed_at = timezone.now()
    revision.save(update_fields=['status', 'reviewed_at'])

    task = revision.task
    task.status = 'COMPLETED'
    task.save(update_fields=['status', 'updated_at'])

    notification = Notification.objects.create(
        company=task.company,
        recipient=task.assigned_to,
        sender=request.user,
        title='Revised work approved',
        message=f'Your revised work for "{task.title}" has been approved.',
        priority='IMPORTANT',
        notification_type='REVISION',
        link='/project-management/employee/tasks/'
    )

    send_notification_to_user(notification)

    messages.success(
        request,
        f'Task "{task.title}" has been approved.'
    )

    return redirect('projects:manager-task-reviews')

@login_required
def manager_deadlines(request):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    company = request.user.company
    dept = _get_manager_dept(request.user)

    if not company:
        messages.error(request, 'No company is associated with your account.')
        return redirect('manager-dashboard')

    today = timezone.now().date()

    projects = Project.objects.filter(
        company=company,
        deadline__isnull=False
    )

    tasks = Task.objects.filter(
        company=company,
        due_date__isnull=False
    )

    if dept:
        projects = projects.filter(
            Q(department=dept) |
            Q(project_manager=request.user)
        ).distinct()

        tasks = tasks.filter(
            Q(department=dept) |
            Q(project__department=dept) |
            Q(created_by=request.user) |
            Q(project__project_manager=request.user)
        ).distinct()
    else:
        projects = projects.filter(
            project_manager=request.user
        )

        tasks = tasks.filter(
            Q(created_by=request.user) |
            Q(project__project_manager=request.user)
        ).distinct()

    deadline_items = []

    for project in projects.select_related(
        'project_manager', 'department'
    ):
        deadline_items.append({
            'title': project.title,
            'type': 'Project',
            'related_project': None,
            'assigned_person': project.project_manager,
            'due_date': project.deadline,
            'status': project.status,
            'priority': project.priority,
        })

    for task in tasks.select_related(
        'project', 'assigned_to', 'department'
    ):
        deadline_items.append({
            'title': task.title,
            'type': 'Task',
            'related_project': task.project,
            'assigned_person': task.assigned_to,
            'due_date': task.due_date,
            'status': task.status,
            'priority': task.priority,
        })

    deadline_items.sort(key=lambda item: item['due_date'])

    total_deadlines = len(deadline_items)

    completed_count = sum(
        1 for item in deadline_items
        if item['status'] == 'COMPLETED'
    )

    overdue_count = sum(
        1 for item in deadline_items
        if item['due_date'] < today
        and item['status'] not in ['COMPLETED', 'CANCELLED']
    )

    upcoming_count = sum(
        1 for item in deadline_items
        if item['due_date'] >= today
        and item['status'] not in ['COMPLETED', 'CANCELLED']
    )

    context = {
        'department': dept,
        'deadlines': deadline_items,
        'total_deadlines': total_deadlines,
        'upcoming_count': upcoming_count,
        'overdue_count': overdue_count,
        'completed_count': completed_count,
        'today': today,
    }

    return render(
        request,
        'projects/manager/manager_deadlines.html',
        context
    )

@login_required
def employee_deadlines(request):
    if request.user.role != 'EMPLOYEE':
        return redirect('dashboard-redirect')

    user = request.user

    if not user.company:
        messages.error(request, 'No company is associated with your account.')
        return redirect('employee-dashboard')

    today = timezone.now().date()
    next_week = today + timezone.timedelta(days=7)

    tasks = Task.objects.filter(
        company=user.company,
        assigned_to=user,
        due_date__isnull=False
    ).select_related(
        'project',
        'department'
    ).order_by('due_date')

    active_tasks = tasks.exclude(
        status__in=['COMPLETED', 'CANCELLED']
    )

    overdue_tasks = active_tasks.filter(
        due_date__lt=today
    )

    today_tasks = active_tasks.filter(
        due_date=today
    )

    upcoming_tasks = active_tasks.filter(
        due_date__gt=today,
        due_date__lte=next_week
    )

    completed_tasks = tasks.filter(
        status='COMPLETED'
    )

    context = {
        'department': user.department,
        'overdue_tasks': overdue_tasks,
        'today_tasks': today_tasks,
        'upcoming_tasks': upcoming_tasks,
        'completed_tasks': completed_tasks,
        'total_deadlines': tasks.count(),
        'overdue_count': overdue_tasks.count(),
        'today_count': today_tasks.count(),
        'upcoming_count': upcoming_tasks.count(),
        'completed_count': completed_tasks.count(),
        'today': today,
    }

    return render(
        request,
        'projects/employee/employee_deadlines.html',
        context
    )

@login_required
def manager_reports(request):

    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    company = request.user.company
    dept = _get_manager_dept(request.user)

    if not company:
        messages.error(request, 'No company is associated with your account.')
        return redirect('manager-dashboard')

    today = timezone.now().date()

    # Department projects
    projects = Project.objects.filter(company=company)

    if dept:
        projects = projects.filter(
            Q(department=dept) |
            Q(project_manager=request.user)
        ).distinct()
    else:
        projects = projects.filter(
            project_manager=request.user
        )

    # Department tasks
    tasks = Task.objects.filter(company=company)

    if dept:
        tasks = tasks.filter(
            Q(department=dept) |
            Q(project__department=dept) |
            Q(project__project_manager=request.user)
        ).distinct()
    else:
        tasks = tasks.filter(
            Q(created_by=request.user) |
            Q(project__project_manager=request.user)
        ).distinct()

    # PROJECT ANALYTICS
    project_status = {
        'not_started': projects.filter(status='NOT_STARTED').count(),
        'in_progress': projects.filter(status='IN_PROGRESS').count(),
        'on_hold': projects.filter(status='ON_HOLD').count(),
        'completed': projects.filter(status='COMPLETED').count(),
        'cancelled': projects.filter(status='CANCELLED').count(),
    }

    # TASK ANALYTICS
    task_status = {
        'todo': tasks.filter(status='TODO').count(),
        'in_progress': tasks.filter(status='IN_PROGRESS').count(),
        'in_review': tasks.filter(status='IN_REVIEW').count(),
        'completed': tasks.filter(status='COMPLETED').count(),
    }

    # DEADLINE ANALYTICS
    overdue_projects = projects.filter(
        deadline__lt=today
    ).exclude(
        status__in=['COMPLETED', 'CANCELLED']
    ).count()

    overdue_tasks = tasks.filter(
        due_date__lt=today
    ).exclude(
        status='COMPLETED'
    ).count()

    upcoming_projects = projects.filter(
        deadline__gte=today
    ).exclude(
        status__in=['COMPLETED', 'CANCELLED']
    ).count()

    upcoming_tasks = tasks.filter(
        due_date__gte=today
    ).exclude(
        status='COMPLETED'
    ).count()

    # EMPLOYEE WORKLOAD
    employee_workload = tasks.filter(
        assigned_to__isnull=False
    ).values(
        'assigned_to_id',
        'assigned_to__first_name',
        'assigned_to__username'
    ).annotate(
        total_tasks=Count('id'),
        completed_tasks=Count(
            'id',
            filter=Q(status='COMPLETED')
        )
    ).order_by('-total_tasks')

    employee_reports = []

    for employee in employee_workload:
        name = (
            employee['assigned_to__first_name']
            or employee['assigned_to__username']
        )

        total = employee['total_tasks']
        completed = employee['completed_tasks']

        employee_reports.append({
            'name': name,
            'total_tasks': total,
            'completed_tasks': completed,
            'pending_tasks': total - completed,
            'completion_rate': round(
                (completed / total) * 100
            ) if total else 0,
        })

    # MONTHLY TASK CREATION TREND
    monthly_activity = tasks.annotate(
        month=TruncMonth('created_at')
    ).values(
        'month'
    ).annotate(
        total=Count('id')
    ).order_by('month')

    monthly_reports = [
        {
            'month': item['month'].strftime('%b %Y'),
            'total': item['total'],
        }
        for item in monthly_activity
    ]

    total_projects = projects.count()
    total_tasks = tasks.count()

    completed_tasks = task_status['completed']

    context = {
        'department': dept,

        'total_projects': total_projects,
        'total_tasks': total_tasks,

        'completed_projects': project_status['completed'],
        'completed_tasks': completed_tasks,

        'project_status': project_status,
        'task_status': task_status,

        'overdue_projects': overdue_projects,
        'overdue_tasks': overdue_tasks,

        'upcoming_projects': upcoming_projects,
        'upcoming_tasks': upcoming_tasks,

        'task_completion_rate': round(
            (completed_tasks / total_tasks) * 100
        ) if total_tasks else 0,

        'employee_reports': employee_reports,
        'monthly_reports': monthly_reports,
    }

    return render(
        request,
        'projects/manager/manager_reports.html',
        context
    )



@login_required
@require_POST
def employee_submit_work(request, task_id):

    if request.user.role != 'EMPLOYEE':
        return redirect('dashboard-redirect')

    task = get_object_or_404(
        Task.objects.select_related(
            'project',
            'department',
            'created_by'
        ),
        id=task_id,
        company=request.user.company,
        assigned_to=request.user
    )

    description = request.POST.get('description', '').strip()
    github_url = request.POST.get('github_url', '').strip()
    commit_url = request.POST.get('commit_url', '').strip()
    attachments = request.FILES.getlist('attachments')

    if not description:
        messages.error(request, 'Please describe the work you completed.')
        return redirect('projects:employee-tasks')

    if len(attachments) > 5:
        messages.error(request, 'You can upload a maximum of 5 attachments.')
        return redirect('projects:employee-tasks')

    try:
        validate_work_submission_attachments(attachments)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect('projects:employee-tasks')

    if task.status == 'COMPLETED':
        messages.error(request, 'This task has already been completed.')
        return redirect('projects:employee-tasks')

    if task.work_submissions.filter(status='PENDING').exists():
        messages.error(request, 'You already have a submission awaiting review.')
        return redirect('projects:employee-tasks')

    submission = WorkSubmission.objects.create(
        task=task,
        submitted_by=request.user,
        description=description,
        github_url=github_url,
        commit_url=commit_url
    )

    for uploaded_file in attachments:
        WorkSubmissionAttachment.objects.create(
            submission=submission,
            file=uploaded_file
        )

    task.status = 'IN_REVIEW'
    task.save(update_fields=['status', 'updated_at'])

    manager_ids = {
        task.created_by_id,
        task.project.project_manager_id,
    }

    if task.department and task.department.manager_id:
        manager_ids.add(task.department.manager_id)

    manager_ids.discard(None)

    managers = get_user_model().objects.filter(
        id__in=manager_ids,
        company=task.company,
        role__in=['MANAGER', 'BUSINESS_OWNER'],
        is_active=True
    )

    for manager in managers:
        notification = Notification.objects.create(
            company=task.company,
            recipient=manager,
            sender=request.user,
            title='Work submitted for review',
            message=f'{request.user.username} submitted work for "{task.title}".',
            priority='IMPORTANT',
            notification_type='TASK',
            link='/project-management/manager/task-reviews/'
        )

        send_notification_to_user(notification)

    messages.success(
        request,
        'Your work has been submitted successfully.'
    )

    return redirect('projects:employee-tasks')

@login_required
@require_POST
def manager_approve_submission(request, submission_id):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    dept = _get_manager_dept(request.user)

    submissions = WorkSubmission.objects.filter(
        task__company=request.user.company,
        status='PENDING'
    )

    if dept:
        submissions = submissions.filter(
            Q(task__department=dept) |
            Q(task__project__department=dept) |
            Q(task__project__project_manager=request.user)
        ).distinct()
    else:
        submissions = submissions.filter(
            Q(task__created_by=request.user) |
            Q(task__project__project_manager=request.user)
        ).distinct()

    submission = get_object_or_404(submissions, id=submission_id)

    submission.status = 'APPROVED'
    submission.reviewed_by = request.user
    submission.reviewed_at = timezone.now()
    submission.save(update_fields=[
        'status', 'reviewed_by', 'reviewed_at'
    ])

    task = submission.task
    task.status = 'COMPLETED'
    task.save(update_fields=['status', 'updated_at'])

    Notification.objects.create(
        company=task.company,
        recipient=submission.submitted_by,
        sender=request.user,
        title='Work submission approved',
        message=f'Your work for "{task.title}" has been approved.',
        priority='IMPORTANT',
        notification_type='TASK',
        link='/project-management/employee/tasks/'
    )

    messages.success(request, 'Employee work has been approved.')
    return redirect('projects:manager-task-reviews')


@login_required
@require_POST
def manager_request_submission_changes(request, submission_id):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    dept = _get_manager_dept(request.user)

    submissions = WorkSubmission.objects.filter(
        task__company=request.user.company,
        status='PENDING'
    )

    if dept:
        submissions = submissions.filter(
            Q(task__department=dept) |
            Q(task__project__department=dept) |
            Q(task__project__project_manager=request.user)
        ).distinct()
    else:
        submissions = submissions.filter(
            Q(task__created_by=request.user) |
            Q(task__project__project_manager=request.user)
        ).distinct()

    submission = get_object_or_404(submissions, id=submission_id)

    feedback = request.POST.get('review_feedback', '').strip()

    if not feedback:
        messages.error(request, 'Please provide feedback before requesting changes.')
        return redirect('projects:manager-task-reviews')

    submission.status = 'CHANGES_REQUESTED'
    submission.review_feedback = feedback
    submission.reviewed_by = request.user
    submission.reviewed_at = timezone.now()
    submission.save(update_fields=[
        'status', 'review_feedback', 'reviewed_by', 'reviewed_at'
    ])

    task = submission.task
    task.status = 'IN_PROGRESS'
    task.save(update_fields=['status', 'updated_at'])

    notification = Notification.objects.create(
        company=task.company,
        recipient=submission.submitted_by,
        sender=request.user,
        title='Changes requested on your submission',
        message=f'Your submission for "{task.title}" needs corrections. Please check the feedback.',
        priority='IMPORTANT',
        notification_type='TASK',
        link='/project-management/employee/tasks/'
    )

    send_notification_to_user(notification)

@login_required
def manager_work_submissions(request):
    if request.user.role != 'MANAGER':
        return redirect('dashboard-redirect')

    company = request.user.company
    dept = _get_manager_dept(request.user)

    submissions = WorkSubmission.objects.filter(
        task__company=company
    )

    if dept:
        submissions = submissions.filter(
            Q(task__department=dept) |
            Q(task__project__department=dept) |
            Q(task__project__project_manager=request.user)
        ).distinct()
    else:
        submissions = submissions.filter(
            Q(task__created_by=request.user) |
            Q(task__project__project_manager=request.user)
        ).distinct()

    submissions = submissions.select_related(
        'task',
        'task__project',
        'submitted_by',
        'reviewed_by'
    ).prefetch_related(
        'attachments'
    ).order_by('-submitted_at')

    context = {
        'submissions': submissions,
        'submission_pending_count': submissions.filter(status='PENDING').count(),
        'submission_approved_count': submissions.filter(status='APPROVED').count(),
        'submission_changes_count': submissions.filter(status='CHANGES_REQUESTED').count(),
    }

    return render(
        request,
        'projects/manager/manager_work_submissions.html',
        context
    )

@login_required
def owner_project_quotation(request, project_id):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    project = get_object_or_404(
        Project.objects.select_related('customer', 'company'),
        id=project_id,
        company=request.user.company
    )

    if not project.customer:
        messages.error(request, 'This project has no registered customer.')
        return redirect('projects:owner-projects-hub')

    commercial = getattr(project, 'commercial', None)

    if request.method == 'POST':

        if commercial and commercial.quote_status == 'ACCEPTED':
            messages.error(request, 'An accepted quotation cannot be changed.')
            return redirect('projects:owner-project-quotation', project_id=project.id)

        try:
            total = Decimal(request.POST.get('total_amount', '0'))
            advance_percent = Decimal(request.POST.get('advance_percentage', '0'))
            development_percent = Decimal(request.POST.get('development_percentage', '0'))
            final_percent = Decimal(request.POST.get('final_percentage', '0'))

            if total <= 0:
                raise ValueError('Quotation amount must be greater than zero.')

            if min(advance_percent, development_percent, final_percent) <= 0:
                raise ValueError('All three payment percentages must be greater than zero.')

            if advance_percent + development_percent + final_percent != Decimal('100'):
                raise ValueError('Payment percentages must total exactly 100%.')

        except (InvalidOperation, ValueError) as error:
            messages.error(request, str(error))
            return redirect('projects:owner-project-quotation', project_id=project.id)

        payment_terms = request.POST.get('payment_terms', '').strip()

        advance_amount = (total * advance_percent / 100).quantize(Decimal('0.01'))
        development_amount = (total * development_percent / 100).quantize(Decimal('0.01'))
        final_amount = total - advance_amount - development_amount

        with transaction.atomic():

            commercial, created = ProjectCommercial.objects.get_or_create(
                project=project,
                defaults={
                    'total_amount': total,
                    'payment_terms': payment_terms,
                    'quote_status': 'SENT',
                }
            )

            commercial.total_amount = total
            commercial.payment_terms = payment_terms
            commercial.quote_status = 'SENT'
            commercial.save()

            ProjectPaymentMilestone.objects.filter(
                project=project
            ).delete()

            ProjectPaymentMilestone.objects.bulk_create([
                ProjectPaymentMilestone(
                    project=project,
                    title='Advance Payment',
                    stage='ADVANCE',
                    amount=advance_amount,
                    percentage=advance_percent,
                ),
                ProjectPaymentMilestone(
                    project=project,
                    title='Development Payment',
                    stage='DEVELOPMENT',
                    amount=development_amount,
                    percentage=development_percent,
                ),
                ProjectPaymentMilestone(
                    project=project,
                    title='Final Payment',
                    stage='FINAL',
                    amount=final_amount,
                    percentage=final_percent,
                ),
            ])

            project.budget = total
            project.save(update_fields=['budget'])

        messages.success(request, 'Quotation and payment schedule sent to the customer.')
        return redirect('projects:owner-projects-hub')

    milestones = (
        project.payment_milestones.all()
        if commercial else []
    )

    return render(request, 'projects/owner/project_quotation.html', {
        'project': project,
        'commercial': commercial,
        'milestones': milestones,
    })

@login_required
@require_POST
def customer_accept_quotation(request, project_id):

    project = get_object_or_404(
        Project.objects.select_related('company', 'customer'),
        id=project_id,
        customer=request.user
    )

    commercial = get_object_or_404(
        ProjectCommercial,
        project=project
    )

    if commercial.quote_status != 'SENT':
        messages.error(
            request,
            'This quotation is not available for acceptance.'
        )
        return redirect('projects:customer-projects')

    commercial.quote_status = 'ACCEPTED'
    commercial.customer_accepted_at = timezone.now()
    commercial.save(update_fields=[
        'quote_status',
        'customer_accepted_at',
        'updated_at'
    ])

    owner = get_user_model().objects.filter(
        company=project.company,
        role='BUSINESS_OWNER',
        is_active=True
    ).first()

    if owner:
        notification = Notification.objects.create(
            company=project.company,
            recipient=owner,
            sender=request.user,
            title='Quotation accepted',
            message=(
                f'{request.user.username} accepted the quotation '
                f'for "{project.title}".'
            ),
            priority='IMPORTANT',
            notification_type='PROJECT',
            link='/project-management/owner/projects/'
        )

        send_notification_to_user(notification)

    messages.success(
        request,
        'Quotation accepted successfully.'
    )

    return redirect('projects:customer-projects')


@login_required
@require_POST
def customer_decline_quotation(request, project_id):

    project = get_object_or_404(
        Project.objects.select_related('company', 'customer'),
        id=project_id,
        customer=request.user
    )

    commercial = get_object_or_404(
        ProjectCommercial,
        project=project
    )

    if commercial.quote_status != 'SENT':
        messages.error(
            request,
            'This quotation is not available for declining.'
        )
        return redirect('projects:customer-projects')

    commercial.quote_status = 'DECLINED'
    commercial.save(update_fields=['quote_status', 'updated_at'])

    owner = get_user_model().objects.filter(
        company=project.company,
        role='BUSINESS_OWNER',
        is_active=True
    ).first()

    if owner:
        notification = Notification.objects.create(
            company=project.company,
            recipient=owner,
            sender=request.user,
            title='Quotation declined',
            message=(
                f'{request.user.username} declined the quotation '
                f'for "{project.title}".'
            ),
            priority='IMPORTANT',
            notification_type='PROJECT',
            link='/project-management/owner/projects/'
        )

        send_notification_to_user(notification)

    messages.success(
        request,
        'You have declined the quotation.'
    )

    return redirect('projects:customer-projects')

@login_required
def customer_submit_payment(request, project_id, milestone_id):

    project = get_object_or_404(
        Project.objects.select_related('commercial'),
        id=project_id,
        customer=request.user
    )

    if project.commercial.quote_status != 'ACCEPTED':
        messages.error(request, 'Accept the quotation before making payments.')
        return redirect('projects:customer-projects')

    milestone = get_object_or_404(
        ProjectPaymentMilestone,
        id=milestone_id,
        project=project
    )

    milestones = list(project.payment_milestones.order_by('id'))

    next_payment = next(
        (item for item in milestones if item.status != 'VERIFIED'),
        None
    )

    if next_payment is None or next_payment.id != milestone.id:
        messages.error(request, 'This payment is not currently available.')
        return redirect('projects:customer-projects')

    if milestone.status not in ['REQUESTED', 'REJECTED']:
        messages.error(
            request,
            'The owner has not requested this payment yet.'
        )
        return redirect('projects:customer-projects')

    if milestone.stage == 'FINAL' and project.status != 'COMPLETED':
        messages.error(
            request,
            'Final payment is available only after project completion.'
        )
        return redirect('projects:customer-projects')

    if request.method == 'POST':

        if milestone.status not in ['REQUESTED', 'REJECTED']:
            messages.error(
                request,
                'This payment has not been requested or has already been submitted.'
            )
            return redirect('projects:customer-projects')

        reference = request.POST.get('transaction_reference', '').strip()
        note = request.POST.get('customer_note', '').strip()
        proof = request.FILES.get('payment_proof')

        if not reference:
            messages.error(request, 'Please enter the transaction reference.')
            return redirect(
                'projects:customer-submit-payment',
                project_id=project.id,
                milestone_id=milestone.id
            )

        milestone.transaction_reference = reference
        milestone.customer_note = note
        milestone.payment_proof = proof
        milestone.status = 'SUBMITTED'
        milestone.submitted_at = timezone.now()
        milestone.owner_note = ''
        milestone.verified_by = None
        milestone.verified_at = None

        milestone.save()

        owner = get_user_model().objects.filter(
            company=project.company,
            role='BUSINESS_OWNER',
            is_active=True
        ).first()

        if owner:
            notification = Notification.objects.create(
                company=project.company,
                recipient=owner,
                sender=request.user,
                title='Payment submitted for verification',
                message=f'{request.user.username} submitted a payment for the {milestone.stage} milestone of "{project.title}".',
                priority='IMPORTANT',
                notification_type='PROJECT',
                link='/project-management/owner/projects/'
            )

            send_notification_to_user(notification)

        messages.success(request, 'Payment submitted for verification.')
        return redirect('projects:customer-projects')

    return render(
        request,
        'projects/customer/submit_payment.html',
        {
            'project': project,
            'milestone': milestone,
        }
    )

@login_required
def customer_submit_payment(request, project_id, milestone_id):

    project = get_object_or_404(
        Project.objects.select_related('commercial'),
        id=project_id,
        customer=request.user
    )

    if project.commercial.quote_status != 'ACCEPTED':
        messages.error(request, 'Accept the quotation before making payments.')
        return redirect('projects:customer-projects')

    milestone = get_object_or_404(
        ProjectPaymentMilestone,
        id=milestone_id,
        project=project
    )

    milestones = list(project.payment_milestones.order_by('id'))

    # Find the first payment that has not been verified.
    next_payment = next(
        (item for item in milestones if item.status != 'VERIFIED'),
        None
    )

    if next_payment is None or next_payment.id != milestone.id:
        messages.error(request, 'This payment is not currently available.')
        return redirect('projects:customer-projects')

    if milestone.status not in ['REQUESTED', 'REJECTED']:
        messages.error(
            request,
            'The owner has not requested this payment yet.'
        )
        return redirect('projects:customer-projects')

    if milestone.stage == 'FINAL' and project.status != 'COMPLETED':
        messages.error(
            request,
            'Final payment is available only after project completion.'
        )
        return redirect('projects:customer-projects')

    if request.method == 'POST':

        if milestone.status not in ['REQUESTED', 'REJECTED']:
            messages.error(request, 'This payment has not been requested or has already been submitted.')
            return redirect('projects:customer-projects')

        reference = request.POST.get('transaction_reference', '').strip()
        note = request.POST.get('customer_note', '').strip()
        proof = request.FILES.get('payment_proof')

        if not reference:
            messages.error(request, 'Please enter the transaction reference.')
            return redirect(
                'projects:customer-submit-payment',
                project_id=project.id,
                milestone_id=milestone.id
            )

        milestone.transaction_reference = reference
        milestone.customer_note = note
        milestone.payment_proof = proof
        milestone.status = 'SUBMITTED'
        milestone.submitted_at = timezone.now()
        milestone.owner_note = ''
        milestone.verified_by = None
        milestone.verified_at = None

        milestone.save()

        messages.success(request, 'Payment submitted for verification.')
        return redirect('projects:customer-projects')

    return render(
        request,
        'projects/customer/submit_payment.html',
        {
            'project': project,
            'milestone': milestone,
        }
    )


@login_required
def owner_project_payments(request):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    payments = ProjectPaymentMilestone.objects.filter(
        project__company=request.user.company,
        status='SUBMITTED'
    ).select_related(
        'project',
        'project__customer'
    ).order_by('-submitted_at')

    return render(
        request,
        'projects/owner/project_payments.html',
        {
            'payments': payments,
        }
    )

@login_required
@require_POST
def owner_verify_project_payment(request, project_id, milestone_id):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    project = get_object_or_404(
        Project,
        id=project_id,
        company=request.user.company
    )

    milestone = get_object_or_404(
        ProjectPaymentMilestone,
        id=milestone_id,
        project=project
    )

    if milestone.status != 'SUBMITTED':
        messages.error(request, 'This payment is not waiting for verification.')
        return redirect('projects:owner-projects-hub')

    action = request.POST.get('action')
    owner_note = request.POST.get('owner_note', '').strip()

    if action == 'VERIFY':

        previous_pending = project.payment_milestones.filter(
            id__lt=milestone.id
        ).exclude(status='VERIFIED').exists()

        if previous_pending:
            messages.error(request, 'Verify the previous payments first.')
            return redirect('projects:owner-projects-hub')

        milestone.status = 'VERIFIED'
        milestone.verified_by = request.user
        milestone.verified_at = timezone.now()
        milestone.owner_note = owner_note
        milestone.save()

        notification_title = 'Payment verified'
        notification_message = (
            f'Your payment for the {milestone.stage} milestone '
            f'of "{project.title}" has been verified.'
        )

    elif action == 'REJECT':

        if not owner_note:
            messages.error(request, 'Please provide a reason for rejecting the payment.')
            return redirect('projects:owner-projects-hub')

        milestone.status = 'REJECTED'
        milestone.owner_note = owner_note
        milestone.save()

        notification_title = 'Payment rejected'
        notification_message = (
            f'Your payment for the {milestone.stage} milestone '
            f'of "{project.title}" was rejected. Reason: {owner_note}'
        )

    else:
        messages.error(request, 'Invalid payment action.')
        return redirect('projects:owner-projects-hub')

    if project.customer:
        notification = Notification.objects.create(
            company=project.company,
            recipient=project.customer,
            sender=request.user,
            title=notification_title,
            message=notification_message,
            priority='IMPORTANT',
            notification_type='PROJECT',
            link='/project-management/customer/projects/'
        )

        send_notification_to_user(notification)

    if action == 'VERIFY':
        messages.success(request, 'Payment verified successfully.')
    else:
        messages.success(request, 'Payment rejected.')

    return redirect('projects:owner-projects-hub')

@login_required
@require_POST
def owner_send_payment_request(request, milestone_id):

    if request.user.role != 'BUSINESS_OWNER':
        return redirect('dashboard-redirect')

    milestone = get_object_or_404(
        ProjectPaymentMilestone.objects.select_related('project'),
        id=milestone_id,
        project__company=request.user.company
    )

    project = milestone.project

    commercial = getattr(project, 'commercial', None)

    if not commercial or commercial.quote_status != 'ACCEPTED':
        messages.error(request, 'The project quotation must be accepted first.')
        return redirect('projects:owner-projects-hub')

    if milestone.status != 'PENDING':
        messages.error(request, 'This payment is not available for a new request.')
        return redirect('projects:owner-projects-hub')

    milestones = list(project.payment_milestones.order_by('id'))

    next_payment = next(
        (payment for payment in milestones if payment.status != 'VERIFIED'),
        None
    )

    if not next_payment or next_payment.id != milestone.id:
        messages.error(request, 'Verify the previous payment before requesting the next one.')
        return redirect('projects:owner-projects-hub')

    if milestone.stage == 'FINAL' and project.status != 'COMPLETED':
        messages.error(request, 'The project must be completed before requesting final payment.')
        return redirect('projects:owner-projects-hub')

    milestone.status = 'REQUESTED'
    milestone.save(update_fields=['status', 'updated_at'])

    if project.customer:
        notification = Notification.objects.create(
            company=project.company,
            recipient=project.customer,
            sender=request.user,
            title='Payment request received',
            message=f'The Business Owner has requested payment for "{milestone.title}" in project "{project.title}".',
            priority='IMPORTANT',
            notification_type='PROJECT',
            link='/project-management/customer/projects/'
        )

        send_notification_to_user(notification)

    messages.success(
        request,
        f'{milestone.title} request sent to the customer.'
    )

    return redirect('projects:owner-projects-hub')

@login_required
@require_POST
def create_razorpay_order(request, project_id, milestone_id):

    project = get_object_or_404(
        Project,
        id=project_id,
        customer=request.user
    )

    milestone = get_object_or_404(
        ProjectPaymentMilestone,
        id=milestone_id,
        project=project
    )

    # Check quotation acceptance
    if project.commercial.quote_status != 'ACCEPTED':
        return JsonResponse({
            'success': False,
            'message': 'Quotation has not been accepted.'
        }, status=400)

    # Check payment eligibility
    if milestone.status != 'REQUESTED':
        return JsonResponse({
            'success': False,
            'message': 'This milestone is not available for payment.'
        }, status=400)

    # Check previous milestones
    previous_milestones = ProjectPaymentMilestone.objects.filter(
        project=project,
        id__lt=milestone.id
    )

    if previous_milestones.exclude(
        status__in=['PAID', 'VERIFIED']
    ).exists():
        return JsonResponse({
            'success': False,
            'message': 'Previous milestone payment is pending.'
        }, status=400)

    # Final payment restriction
    if milestone.stage == 'FINAL' and project.status != 'COMPLETED':
        return JsonResponse({
            'success': False,
            'message': 'Final payment is available after project completion.'
        }, status=400)

    amount_paise = int(
        Decimal(str(milestone.amount)) * 100
    )

    if amount_paise <= 0:
        return JsonResponse({
            'success': False,
            'message': 'Invalid payment amount.'
        }, status=400)

    try:

        razorpay_order = razorpay_client.order.create({
            'amount': amount_paise,
            'currency': 'INR',
            'receipt': f'project_{project.id}_milestone_{milestone.id}',
        })

        RazorpayPayment.objects.create(
            milestone=milestone,
            customer=request.user,
            razorpay_order_id=razorpay_order['id'],
            amount_paise=amount_paise,
            currency='INR'
        )

        return JsonResponse({
            'success': True,
            'order_id': razorpay_order['id'],
            'amount': amount_paise,
            'currency': 'INR',
            'key': settings.RAZORPAY_KEY_ID,
            'customer_name': request.user.get_full_name(),
            'customer_email': request.user.email,
        })

    except Exception as e:

        return JsonResponse({
            'success': False,
            'message': 'Unable to create payment order.'
        }, status=500)

@login_required
@require_POST
def verify_razorpay_payment(request):

    try:
        data = json.loads(request.body)

        razorpay_order_id = data.get('razorpay_order_id')
        razorpay_payment_id = data.get('razorpay_payment_id')
        razorpay_signature = data.get('razorpay_signature')

        if not all([
            razorpay_order_id,
            razorpay_payment_id,
            razorpay_signature
        ]):
            return JsonResponse({
                'success': False,
                'message': 'Missing payment details.'
            }, status=400)

        payment = get_object_or_404(
            RazorpayPayment,
            razorpay_order_id=razorpay_order_id,
            customer=request.user
        )

        if payment.status == 'PAID':
            return JsonResponse({
                'success': True,
                'message': 'Payment already verified.'
            })

        razorpay_client.utility.verify_payment_signature({
            'razorpay_order_id': razorpay_order_id,
            'razorpay_payment_id': razorpay_payment_id,
            'razorpay_signature': razorpay_signature
        })

        with transaction.atomic():

            payment = RazorpayPayment.objects.select_for_update().get(
                id=payment.id
            )

            if payment.status == 'PAID':
                return JsonResponse({
                    'success': True,
                    'message': 'Payment already verified.'
                })

            if payment.status != 'CREATED':
                return JsonResponse({
                    'success': False,
                    'message': 'Payment is not in a valid state.'
                }, status=400)

            payment.razorpay_payment_id = razorpay_payment_id
            payment.razorpay_signature = razorpay_signature
            payment.status = 'PAID'
            payment.paid_at = timezone.now()
            payment.save()

            milestone = ProjectPaymentMilestone.objects.select_for_update().get(
                id=payment.milestone_id
            )

            milestone.status = 'PAID'
            milestone.save(update_fields=['status'])

        project = milestone.project

        owner = get_user_model().objects.filter(
            company=project.company,
            role='BUSINESS_OWNER',
            is_active=True
        ).first()

        if owner:
            notification = Notification.objects.create(
                company=project.company,
                recipient=owner,
                sender=request.user,
                title='Payment received',
                message=f'{request.user.username} completed the Razorpay payment for "{milestone.title}" in project "{project.title}".',
                priority='IMPORTANT',
                notification_type='PROJECT',
                link='/project-management/owner/projects/'
            )

            send_notification_to_user(notification)

        return JsonResponse({
            'success': True,
            'message': 'Payment verified successfully.'
        })

    except razorpay.errors.SignatureVerificationError:
        return JsonResponse({
            'success': False,
            'message': 'Payment signature verification failed.'
        }, status=400)

    except Exception:
        return JsonResponse({
            'success': False,
            'message': 'Unable to verify payment.'
        }, status=500)