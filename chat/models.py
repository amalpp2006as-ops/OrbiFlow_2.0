import uuid

from django.conf import settings
from django.db import models

from organization.models import Company, Department


class ChatRoom(models.Model):
    ROOM_TYPES = (
        ('ALL_STAFF', 'All Staff'),
        ('MANAGERS', 'Managers Only'),
        ('DEPARTMENT', 'Department Team'),
        ('DIRECT', 'Direct Message'),
    )

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='chat_rooms'
    )

    department = models.ForeignKey(
        Department,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='chat_rooms'
    )

    name = models.CharField(max_length=150)

    room_type = models.CharField(
        max_length=20,
        choices=ROOM_TYPES
    )

    participants = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name='chat_rooms',
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['room_type', 'name']

    def __str__(self):
        return f"{self.company.name} - {self.name}"


class Message(models.Model):
    MESSAGE_TYPES = (
        ('text', 'Text'),
        ('image', 'Image'),
        ('video', 'Video'),
        ('audio', 'Audio'),
        ('voice', 'Voice Note'),
        ('call', 'Call Invite'),
    )

    room = models.ForeignKey(
        ChatRoom,
        on_delete=models.CASCADE,
        related_name='messages'
    )

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='sent_messages'
    )

    ciphertext = models.TextField(blank=True)

    iv = models.CharField(max_length=64, blank=True)

    message_type = models.CharField(
        max_length=15,
        choices=MESSAGE_TYPES,
        default='text'
    )

    attachment = models.FileField(
        upload_to='chat_media/%Y/%m/',
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"{self.sender} in {self.room.name} ({self.message_type})"


class MessageDeletion(models.Model):
    """
    Stores messages hidden from an individual user's chat.

    The original message remains visible to other participants.
    """

    message = models.ForeignKey(
        Message,
        on_delete=models.CASCADE,
        related_name='hidden_for_users'
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='hidden_chat_messages'
    )

    deleted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['message', 'user'],
                name='unique_message_deletion_per_user'
            )
        ]

    def __str__(self):
        return f"Message {self.message_id} hidden for {self.user_id}"


class UserPublicKey(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='public_key'
    )

    public_key_jwk = models.JSONField()

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"PublicKey({self.user})"


class RoomKeyEnvelope(models.Model):
    room = models.ForeignKey(
        ChatRoom,
        on_delete=models.CASCADE,
        related_name='key_envelopes'
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='room_keys'
    )

    encrypted_room_key = models.TextField()

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('room', 'user')

    def __str__(self):
        return f"RoomKey({self.room.name} -> {self.user})"
