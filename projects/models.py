from django.db import models
from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.core.exceptions import ValidationError


# ==========================================
# PROJECT REQUEST
# ==========================================

class ProjectRequest(models.Model):

    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('UNDER_REVIEW', 'Under Review'),
        ('MORE_INFO', 'More Information Required'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
        ('CONVERTED', 'Converted to Project'),
    ]

    PRIORITY_CHOICES = [
        ('LOW', 'Low'),
        ('MEDIUM', 'Medium'),
        ('HIGH', 'High'),
        ('URGENT', 'Urgent'),
    ]

    CATEGORY_CHOICES = [
        ('WEB', 'Web Development'),
        ('APP', 'Mobile App Development'),
        ('SOFTWARE', 'Custom Software Development'),
        ('PORTFOLIO', 'Portfolio Development'),
        ('DESIGN', 'UI/UX Design'),
        ('MARKETING', 'Digital Marketing'),
        ('ECOMMERCE', 'E-commerce Development'),
        ('CLOUD', 'Cloud & Hosting Solutions'),
        ('CYBERSECURITY', 'Cybersecurity & VAPT'),
        ('AI_AUTOMATION', 'AI & Automation'),
        ('IT_SUPPORT', 'IT Support & Maintenance'),
        ('OTHER', 'Other Services'),
    ]

    company = models.ForeignKey(
        'organization.Company',
        on_delete=models.CASCADE,
        related_name='project_requests'
    )

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='submitted_project_requests'
    )

    department = models.ForeignKey(
        'organization.Department',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='project_requests'
    )

    title = models.CharField(max_length=200)

    category = models.CharField(
        max_length=20,
        choices=CATEGORY_CHOICES,
        default='OTHER'
    )

    description = models.TextField()

    problem_statement = models.TextField(blank=True)

    expected_outcome = models.TextField(blank=True)

    technologies = models.CharField(
        max_length=500,
        blank=True
    )

    priority = models.CharField(
        max_length=20,
        choices=PRIORITY_CHOICES,
        default='MEDIUM'
    )

    estimated_start_date = models.DateField(
        null=True,
        blank=True
    )

    expected_completion_date = models.DateField(
        null=True,
        blank=True
    )

    estimated_budget = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True
    )

    reason = models.TextField(blank=True)

    additional_notes = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='PENDING'
    )

    assigned_reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_project_requests'
    )

    review_note = models.TextField(blank=True)

    reviewed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title

    class Meta:
        ordering = ['-created_at']


# ==========================================
# PROJECT REQUEST ATTACHMENTS
# ==========================================

def validate_file_size(file):
    max_size = 10 * 1024 * 1024

    if file.size > max_size:
        raise ValidationError(
            'File size cannot exceed 10 MB.'
        )


class ProjectRequestAttachment(models.Model):

    project_request = models.ForeignKey(
        ProjectRequest,
        on_delete=models.CASCADE,
        related_name='attachments'
    )

    file = models.FileField(
        upload_to='project_requests/',
        validators=[
            FileExtensionValidator(
                allowed_extensions=[
                    'pdf',
                    'png',
                    'jpg',
                    'jpeg',
                    'doc',
                    'docx',
                    'xls',
                    'xlsx',
                    'txt'
                ]
            ),
            validate_file_size
        ]
    )

    original_name = models.CharField(max_length=255)

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.original_name


# ==========================================
# PROJECT REQUEST ACTIVITY HISTORY
# ==========================================

class ProjectRequestActivity(models.Model):

    project_request = models.ForeignKey(
        ProjectRequest,
        on_delete=models.CASCADE,
        related_name='activities'
    )

    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    action = models.CharField(max_length=100)

    description = models.TextField()

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"{self.action} - {self.project_request.title}"


# ==========================================
# OFFICIAL COMPANY PROJECT
# ==========================================

class Project(models.Model):

    STATUS_CHOICES = [
        ('NOT_STARTED', 'Not Started'),
        ('IN_PROGRESS', 'In Progress'),
        ('ON_HOLD', 'On Hold'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    ]

    company = models.ForeignKey(
        'organization.Company',
        on_delete=models.CASCADE,
        related_name='projects'
    )

    customer = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    on_delete=models.SET_NULL,
    null=True,
    blank=True,
    related_name='customer_projects',
    limit_choices_to={'role': 'CUSTOMER'}
)

    project_request = models.OneToOneField(
        ProjectRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='official_project'
    )

    department = models.ForeignKey(
        'organization.Department',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='projects'
    )

    title = models.CharField(max_length=200)

    description = models.TextField()

    project_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='managed_projects'
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_projects'
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='NOT_STARTED'
    )

    priority = models.CharField(
        max_length=20,
        choices=ProjectRequest.PRIORITY_CHOICES,
        default='MEDIUM'
    )

    budget = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True
    )

    start_date = models.DateField(
        null=True,
        blank=True
    )

    deadline = models.DateField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title

    class Meta:
        ordering = ['-created_at']


class DepartmentWorkPackage(models.Model):

    STATUS_CHOICES = [
        ('PLANNED', 'Planned'),
        ('IN_PROGRESS', 'In Progress'),
        ('IN_REVIEW', 'In Review'),
        ('COMPLETED', 'Completed'),
        ('ON_HOLD', 'On Hold'),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='work_packages'
    )

    department = models.ForeignKey(
        'organization.Department',
        on_delete=models.PROTECT,
        related_name='work_packages'
    )

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    deliverables = models.TextField(blank=True)

    start_date = models.DateField(null=True, blank=True)
    deadline = models.DateField(null=True, blank=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='PLANNED'
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_work_packages'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['deadline', 'created_at']

    def __str__(self):
        return f"{self.project.title} - {self.department.name} - {self.title}"


class Task(models.Model):

    STATUS_CHOICES = [
        ('TODO', 'To Do'),
        ('IN_PROGRESS', 'In Progress'),
        ('IN_REVIEW', 'In Review'),
        ('COMPLETED', 'Completed'),
    ]

    company = models.ForeignKey(
        'organization.Company',
        on_delete=models.CASCADE,
        related_name='tasks'
    )

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='tasks'
    )

    department = models.ForeignKey(
        'organization.Department',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tasks'
    )

    title = models.CharField(max_length=200)

    description = models.TextField(blank=True)

    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_tasks'
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_tasks'
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='TODO'
    )

    priority = models.CharField(
        max_length=20,
        choices=ProjectRequest.PRIORITY_CHOICES,
        default='MEDIUM'
    )

    due_date = models.DateField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.title} ({self.project.title})"


class TaskRevision(models.Model):

    STATUS_CHOICES = [
        ('PENDING', 'Changes Requested'),
        ('RESUBMITTED', 'Resubmitted'),
        ('APPROVED', 'Approved'),
    ]

    task = models.ForeignKey(
        Task,
        on_delete=models.CASCADE,
        related_name='revisions'
    )

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='requested_task_revisions'
    )

    feedback = models.TextField()

    employee_response = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='PENDING'
    )

    requested_at = models.DateTimeField(auto_now_add=True)

    resubmitted_at = models.DateTimeField(null=True, blank=True)

    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-requested_at']

    def __str__(self):
        return f"Revision for {self.task.title} - {self.get_status_display()}"
class WorkSubmission(models.Model):

    STATUS_CHOICES = [
        ('PENDING', 'Awaiting Review'),
        ('APPROVED', 'Approved'),
        ('CHANGES_REQUESTED', 'Changes Requested'),
    ]

    task = models.ForeignKey(
        Task,
        on_delete=models.CASCADE,
        related_name='work_submissions'
    )

    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='work_submissions'
    )

    description = models.TextField()

    github_url = models.URLField(blank=True)

    commit_url = models.URLField(blank=True)

    status = models.CharField(
        max_length=25,
        choices=STATUS_CHOICES,
        default='PENDING'
    )

    review_feedback = models.TextField(blank=True)

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_work_submissions'
    )

    submitted_at = models.DateTimeField(auto_now_add=True)

    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-submitted_at']

    def __str__(self):
        return f"Submission for {self.task.title} by {self.submitted_by.username}"


class WorkSubmissionAttachment(models.Model):

    submission = models.ForeignKey(
        WorkSubmission,
        on_delete=models.CASCADE,
        related_name='attachments'
    )

    file = models.FileField(
        upload_to='task_submissions/%Y/%m/',
        validators=[
            FileExtensionValidator(
                allowed_extensions=[
                    'pdf', 'png', 'jpg', 'jpeg', 'webp',
                    'doc', 'docx', 'xls', 'xlsx',
                    'ppt', 'pptx', 'zip', 'txt',
                    'py', 'html', 'css', 'js'
                ]
            )
        ]
    )

    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.file.name

# ==========================================
# PROJECT COMMERCIALS / QUOTATION
# ==========================================

class ProjectCommercial(models.Model):

    QUOTE_STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('SENT', 'Quotation Sent'),
        ('ACCEPTED', 'Accepted'),
        ('DECLINED', 'Declined'),
    ]

    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name='commercial'
    )

    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    payment_terms = models.TextField(blank=True)

    quote_status = models.CharField(
        max_length=20,
        choices=QUOTE_STATUS_CHOICES,
        default='DRAFT'
    )

    customer_accepted_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Quotation - {self.project.title}'


# ==========================================
# PROJECT PAYMENT MILESTONES
# ==========================================

class ProjectPaymentMilestone(models.Model):

    STAGE_CHOICES = [
        ('ADVANCE', 'Advance Payment'),
        ('DEVELOPMENT', 'Development Milestone'),
        ('FINAL', 'Final Payment'),
        ('CUSTOM', 'Custom Payment'),
    ]

    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('REQUESTED', 'Payment Requested'),
        ('SUBMITTED', 'Payment Submitted'),
        ('VERIFIED', 'Verified'),
        ('REJECTED', 'Payment Rejected'),
        ('PAID', 'Paid'),
]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='payment_milestones'
    )

    title = models.CharField(max_length=150)

    stage = models.CharField(
        max_length=20,
        choices=STAGE_CHOICES,
        default='CUSTOM'
    )

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0
    )

    due_date = models.DateField(null=True, blank=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='PENDING'
    )

    transaction_reference = models.CharField(
        max_length=200,
        blank=True
    )

    payment_proof = models.FileField(
        upload_to='project_payments/proofs/',
        null=True,
        blank=True,
        validators=[FileExtensionValidator(
            allowed_extensions=['jpg', 'jpeg', 'png', 'pdf']
        )]
    )

    customer_note = models.TextField(blank=True)
    owner_note = models.TextField(blank=True)

    submitted_at = models.DateTimeField(null=True, blank=True)

    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='verified_project_payments'
    )

    verified_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'{self.project.title} - {self.title}'


# ==========================================
# PROJECT DELIVERY
# ==========================================

class ProjectDelivery(models.Model):

    STATUS_CHOICES = [
        ('PLANNING', 'Planning'),
        ('PREVIEW_SHARED', 'Preview Shared'),
        ('AWAITING_ACCEPTANCE', 'Awaiting Customer Acceptance'),
        ('READY_FOR_RELEASE', 'Ready for Final Release'),
        ('RELEASED', 'Final Delivery Released'),
    ]

    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name='delivery'
    )

    preview_url = models.URLField(blank=True)

    delivery_summary = models.TextField(blank=True)

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default='PLANNING'
    )

    customer_feedback = models.TextField(blank=True)

    customer_accepted_at = models.DateTimeField(null=True, blank=True)

    released_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Delivery - {self.project.title}'


# ==========================================
# PROJECT DELIVERY DOCUMENTS
# ==========================================

class ProjectDeliveryDocument(models.Model):

    VISIBILITY_CHOICES = [
        ('PREVIEW', 'Preview Document'),
        ('FINAL', 'Final Deliverable'),
        ('INTERNAL', 'Internal Document'),
    ]

    delivery = models.ForeignKey(
        ProjectDelivery,
        on_delete=models.CASCADE,
        related_name='documents'
    )

    title = models.CharField(max_length=200)

    file = models.FileField(
        upload_to='project_deliveries/',
        validators=[FileExtensionValidator(
            allowed_extensions=[
                'pdf', 'zip', 'rar', 'doc', 'docx',
                'jpg', 'jpeg', 'png', 'txt'
            ]
        )]
    )

    visibility = models.CharField(
        max_length=10,
        choices=VISIBILITY_CHOICES,
        default='FINAL'
    )

    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title




# ==========================================
# RAZORPAY PAYMENT
# ==========================================

class RazorpayPayment(models.Model):

    STATUS_CHOICES = [
        ('CREATED', 'Created'),
        ('PAID', 'Paid'),
        ('FAILED', 'Failed'),
    ]

    milestone = models.ForeignKey(
        ProjectPaymentMilestone,
        on_delete=models.PROTECT,
        related_name='razorpay_payments'
    )

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='razorpay_payments'
    )

    razorpay_order_id = models.CharField(
        max_length=100,
        unique=True
    )

    razorpay_payment_id = models.CharField(
        max_length=100,
        unique=True,
        null=True,
        blank=True
    )

    amount_paise = models.PositiveBigIntegerField()

    currency = models.CharField(max_length=10, default='INR')

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='CREATED'
    )

    razorpay_signature = models.CharField(max_length=255, blank=True)

    failure_reason = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    paid_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.razorpay_order_id} - {self.status}"

    class Meta:
        ordering = ['-created_at']


