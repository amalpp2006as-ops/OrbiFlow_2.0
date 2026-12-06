import json

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from .models import ChatRoom, Message


class ChatConsumer(AsyncWebsocketConsumer):

    async def connect(self):
        self.user = self.scope['user']
        self.room_id = str(self.scope['url_route']['kwargs']['room_id'])
        self.room_group_name = f'chat_{self.room_id}'

        if not self.user.is_authenticated:
            await self.close()
            return

        is_member = await self.is_room_participant(
            self.room_id,
            self.user.id
        )

        if not is_member:
            await self.close()
            return

        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, 'room_group_name'):
            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )

    async def receive(self, text_data):
        data = json.loads(text_data)

        message_type = data.get('message_type', 'text')
        ciphertext = data.get('ciphertext', '')
        iv = data.get('iv', '')
        attachment_url = data.get('attachment_url', '')

        if not ciphertext and not attachment_url:
            return

        if data.get('message_id'):
            msg_payload = {
                'id': data['message_id'],
                'sender_id': self.user.id,
                'sender_name': self.user.get_full_name() or self.user.username,
                'sender_role': self.user.role,
                'ciphertext': ciphertext,
                'iv': iv,
                'message_type': message_type,
                'attachment_url': attachment_url,
                'created_at': data.get('created_at', ''),
            }

        else:
            msg_payload = await self.save_message(
                self.room_id,
                self.user.id,
                ciphertext,
                iv,
                message_type
            )

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'chat_message',
                'payload': msg_payload
            }
        )

    async def chat_message(self, event):
        await self.send(
            text_data=json.dumps(event['payload'])
        )

    async def message_deleted(self, event):
        """
        Notify everyone connected to this room that a message
        was deleted for everyone.
        """
        await self.send(
            text_data=json.dumps({
                'type': 'message_deleted',
                'message_id': event['message_id']
            })
        )

    @database_sync_to_async
    def is_room_participant(self, room_id, user_id):
        return ChatRoom.objects.filter(
            id=room_id,
            participants__id=user_id
        ).exists()

    @database_sync_to_async
    def save_message(
        self,
        room_id,
        user_id,
        ciphertext,
        iv,
        message_type
    ):
        room = ChatRoom.objects.get(id=room_id)

        msg = Message.objects.create(
            room=room,
            sender_id=user_id,
            ciphertext=ciphertext,
            iv=iv,
            message_type=message_type,
        )

        return {
            'id': msg.id,
            'sender_id': msg.sender.id,
            'sender_name': msg.sender.get_full_name() or msg.sender.username,
            'sender_role': msg.sender.role,
            'ciphertext': msg.ciphertext,
            'iv': msg.iv,
            'message_type': msg.message_type,
            'attachment_url': msg.attachment.url if msg.attachment else '',
            'created_at': msg.created_at.strftime('%I:%M %p'),
        }