from django.conf import settings
from django.db import models


class Notification(models.Model):

    PRIORITY_CHOICES = [
        ('URGENT', 'Urgent'),
        ('IMPORTANT', 'Important'),
        ('GENERAL', 'General'),
    ]

    TYPE_CHOICES = [
        ('PROJECT', 'Project'),
        ('TASK', 'Task'),
        ('REVISION', 'Task Revision'),
        ('DEADLINE', 'Deadline'),
        ('MESSAGE', 'Message'),
        ('ANNOUNCEMENT', 'Announcement'),
        ('SYSTEM', 'System'),
    ]

    company = models.ForeignKey(
        'organization.Company',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='notifications'
    )

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications_received'
    )

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notifications_sent'
    )

    title = models.CharField(max_length=150)

    message = models.TextField()

    priority = models.CharField(
        max_length=20,
        choices=PRIORITY_CHOICES,
        default='GENERAL'
    )

    notification_type = models.CharField(
        max_length=20,
        choices=TYPE_CHOICES,
        default='SYSTEM'
    )

    link = models.CharField(max_length=500, blank=True)

    is_read = models.BooleanField(default=False)

    is_broadcast = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(
                fields=['recipient', 'is_read', 'created_at'],
                name='notif_recipient_read_idx'
            ),
        ]

    def __str__(self):
        return f"{self.title} - {self.recipient.username}"
