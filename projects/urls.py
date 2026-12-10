from django.urls import path
from . import views

app_name = 'projects'

urlpatterns = [

    # Customer Project Requests
    path(
        'customer/request/',
        views.customer_request_project,
        name='customer-request-project'
    ),
    path(
        'customer/my-requests/',
        views.customer_project_requests,
        name='customer-project-requests'
    ),
    path(
        'request/',
        views.request_project,
        name='request-project'
    ),
    path(
        'my-requests/',
        views.my_project_requests,
        name='my-project-requests'
    ),
    path(
        'my-projects/',
        views.customer_projects,
        name='customer-projects'
    ),

    # Business Owner Project Management
    path(
        'owner/hub/',
        views.owner_projects_hub,
        name='owner-projects-hub'
    ),
    path(
        'owner/request/<int:request_id>/review/',
        views.review_project_request,
        name='review-project-request'
    ),
    path(
        'owner/project/<int:project_id>/status/',
        views.update_project_status,
        name='update-project-status'
    ),
    path(
        'owner/project/create/',
        views.create_official_project,
        name='create-official-project'
    ),

    # Business Owner Tasks
    path(
        'owner/tasks/',
        views.owner_tasks_board,
        name='owner-tasks-board'
    ),
    path(
        'owner/tasks/create/',
        views.create_task,
        name='create-task'
    ),
    path(
        'owner/tasks/<int:task_id>/status/',
        views.update_task_status,
        name='update-task-status'
    ),
    path(
        'owner/tasks/<int:task_id>/delete/',
        views.delete_task,
        name='delete-task'
    ),

    # Manager Project Management
    path(
        'manager/request/<int:request_id>/review/',
        views.manager_review_request,
        name='manager-review-request'
    ),
    path(
        'manager/project/<int:project_id>/status/',
        views.manager_update_project_status,
        name='manager-update-project-status'
    ),
    path(
        'manager/project/create/',
        views.manager_create_project,
        name='manager-create-project'
    ),
    path(
        'manager/work-package/create/',
        views.manager_create_work_package,
        name='manager-create-work-package'
    ),
    path(
        'manager/projects/',
        views.manager_projects,
        name='manager-projects'
    ),
    path(
        'manager/project/<int:project_id>/details/',
        views.manager_project_details,
        name='manager-project-details'
    ),

    # Manager Tasks
    path(
        'manager/tasks/create/',
        views.manager_create_task,
        name='manager-create-task'
    ),
    path(
        'manager/tasks/<int:task_id>/status/',
        views.manager_update_task_status,
        name='manager-update-task-status'
    ),
    path(
        'manager/tasks/',
        views.manager_tasks,
        name='manager-tasks'
    ),
    path(
        'manager/task-reviews/',
        views.manager_task_reviews,
        name='manager-task-reviews'
    ),
    path(
        'manager/work-submissions/',
        views.manager_work_submissions,
        name='manager-work-submissions'
    ),
    path(
        'manager/tasks/<int:task_id>/request-changes/',
        views.manager_request_changes,
        name='manager-request-changes'
    ),
    path(
        'manager/revisions/<int:revision_id>/approve/',
        views.manager_approve_revision,
        name='manager-approve-revision'
    ),
    path(
        'manager/submissions/<int:submission_id>/approve/',
        views.manager_approve_submission,
        name='manager-approve-submission'
    ),
    path(
        'manager/submissions/<int:submission_id>/request-changes/',
        views.manager_request_submission_changes,
        name='manager-request-submission-changes'
    ),

    # Manager Deadlines and Reports
    path(
        'manager/deadlines/',
        views.manager_deadlines,
        name='manager-deadlines'
    ),
    path(
        'manager/reports/',
        views.manager_reports,
        name='manager-reports'
    ),
    path(
        'manager/request/<int:request_id>/convert/',
        views.manager_convert_request,
        name='manager-convert-request'
    ),

    # Employee Projects and Tasks
    path(
        'employee/projects/',
        views.employee_projects,
        name='employee-projects'
    ),
    path(
        'employee/tasks/',
        views.employee_tasks,
        name='employee-tasks'
    ),
    path(
        'employee/tasks/<int:task_id>/submit/',
        views.employee_submit_work,
        name='employee-submit-work'
    ),
    path(
        'employee/rework-requests/',
        views.employee_rework_requests,
        name='employee-rework-requests'
    ),
    path(
        'employee/revisions/<int:revision_id>/resubmit/',
        views.employee_resubmit_revision,
        name='employee-resubmit-revision'
    ),
    path(
        'employee/deadlines/',
        views.employee_deadlines,
        name='employee-deadlines'
    ),

    # Project Quotations
    path(
        'owner/project/<int:project_id>/quotation/',
        views.owner_project_quotation,
        name='owner-project-quotation'
    ),
    path(
        'customer/project/<int:project_id>/quotation/accept/',
        views.customer_accept_quotation,
        name='customer-accept-quotation'
    ),
    path(
        'customer/project/<int:project_id>/quotation/decline/',
        views.customer_decline_quotation,
        name='customer-decline-quotation'
    ),

    # Customer Payments
    path(
        'customer/project/<int:project_id>/payment/<int:milestone_id>/',
        views.customer_submit_payment,
        name='customer-submit-payment'
    ),
    path(
        'customer/project/<int:project_id>/payment/<int:milestone_id>/create-order/',
        views.create_razorpay_order,
        name='create-razorpay-order'
    ),
    path(
        'customer/payment/verify/',
        views.verify_razorpay_payment,
        name='verify-razorpay-payment'
    ),

    # Business Owner Payments
    path(
        'owner/payments/',
        views.owner_project_payments,
        name='owner-project-payments'
    ),
    path(
        'owner/project/<int:project_id>/payment/<int:milestone_id>/verify/',
        views.owner_verify_project_payment,
        name='owner-verify-project-payment'
    ),
    path(
        'owner/payment/<int:milestone_id>/request/',
        views.owner_send_payment_request,
        name='owner-send-payment-request'
    ),

]