from django.urls import path
from . import views

urlpatterns = [
    path('managers/', views.managers_list, name='managers-list'),
    path('managers/add/', views.add_manager, name='add-manager'),

    path(
        'invite/accept/<uuid:invitation_code>/',
        views.accept_manager_invitation,
        name='accept-manager-invitation'
    ),

    path(
        
        'invite/verify/<uuid:invitation_code>/',
        views.verify_manager_otp,
        name='verify-manager-otp'
    ),

    path('departments/', views.departments_list, name='departments-list'),
    path('departments/add/', views.add_department, name='add-department'),
    path('departments/edit/<int:department_id>/', views.edit_department, name='edit-department'),
    path('departments/toggle/<int:department_id>/', views.toggle_department, name='toggle-department'),

    path('team-members/', views.team_members, name='team-members'),
    path(
        'employee-invitation/<uuid:invitation_code>/',
        views.accept_employee_invitation,
        name='accept-employee-invitation'
    ),
    path('employees/add/', views.add_employee, name='add-employee'),
    path('employees/', views.employees_list, name='employees-list'),
    path('staff/<int:user_id>/toggle-status/', views.toggle_staff_status, name='toggle-staff-status'),
    path('staff/<int:user_id>/remove/', views.remove_staff_member, name='remove-staff-member'),

    path('customers/', views.customers_list, name='customers-list'),
    path('customers/<int:customer_id>/toggle/', views.toggle_customer_status, name='toggle-customer-status'),
    path('crm-customers/', views.crm_customers_list, name='crm-customers-list'),
    path('crm-customers/<int:customer_id>/status/', views.update_customer_status, name='update-customer-status'),
    path('crm-customers/<int:customer_id>/delete/', views.delete_customer, name='delete-crm-customer'),

    path('reports/', views.owner_reports, name='owner-reports'),
    path('settings/', views.owner_settings, name='owner-settings'),
    path('careers/', views.owner_careers, name='owner-careers'),
    path('ai-assistant/', views.owner_ai_assistant, name='owner-ai-assistant'),
]