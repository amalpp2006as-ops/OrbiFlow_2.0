import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from organization.models import Company
from .models import ChatRoom, RoomKeyEnvelope


User = get_user_model()


class RoomKeyAuthorizationTests(TestCase):

    def setUp(self):
        # Create company owner.
        self.owner = User.objects.create_user(
            username='test_owner',
            password='TestPassword123!',
            role='BUSINESS_OWNER'
        )

        # Create company.
        self.company = Company.objects.create(
            name='Test Company',
            email='testcompany@example.com',
            phone='1234567890',
            created_by=self.owner
        )

        self.owner.company = self.company
        self.owner.save()

        # Create two employees who will participate in the room.
        self.employee_one = User.objects.create_user(
            username='test_employee_one',
            password='TestPassword123!',
            role='EMPLOYEE',
            company=self.company
        )

        self.employee_two = User.objects.create_user(
            username='test_employee_two',
            password='TestPassword123!',
            role='EMPLOYEE',
            company=self.company
        )

        # Create a customer who is not a participant.
        self.outsider = User.objects.create_user(
            username='test_outsider',
            password='TestPassword123!',
            role='CUSTOMER',
            company=self.company
        )

        # Create a separate test chat room.
        self.room = ChatRoom.objects.create(
            company=self.company,
            name='Security Test Room',
            room_type='DIRECT'
        )

        self.room.participants.add(
            self.employee_one,
            self.employee_two
        )

        self.url = reverse(
            'chat-room-keys',
            kwargs={'room_id': self.room.id}
        )

    def test_participant_can_retrieve_room_keys(self):
        self.client.force_login(self.employee_one)

        RoomKeyEnvelope.objects.create(
            room=self.room,
            user=self.employee_one,
            encrypted_room_key='encrypted-key-one'
        )

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()['my_encrypted_room_key'],
            'encrypted-key-one'
        )

    def test_participant_can_share_key_with_another_participant(self):
        self.client.force_login(self.employee_one)

        payload = {
            'envelopes': [
                {
                    'user_id': self.employee_two.id,
                    'encrypted_room_key': 'encrypted-key-two'
                }
            ]
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type='application/json'
        )

        self.assertEqual(response.status_code, 200)

        self.assertTrue(
            RoomKeyEnvelope.objects.filter(
                room=self.room,
                user=self.employee_two,
                encrypted_room_key='encrypted-key-two'
            ).exists()
        )

    def test_non_participant_cannot_retrieve_room_keys(self):
        self.client.force_login(self.outsider)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_non_participant_cannot_submit_room_keys(self):
        self.client.force_login(self.outsider)

        payload = {
            'envelopes': [
                {
                    'user_id': self.employee_one.id,
                    'encrypted_room_key': 'unauthorized-key'
                }
            ]
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type='application/json'
        )

        self.assertEqual(response.status_code, 404)

        self.assertFalse(
            RoomKeyEnvelope.objects.filter(
                room=self.room,
                user=self.employee_one
            ).exists()
        )

    def test_participant_cannot_share_key_with_outsider(self):
        self.client.force_login(self.employee_one)

        payload = {
            'envelopes': [
                {
                    'user_id': self.outsider.id,
                    'encrypted_room_key': 'unauthorized-key'
                }
            ]
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type='application/json'
        )

        self.assertEqual(response.status_code, 403)

        self.assertFalse(
            RoomKeyEnvelope.objects.filter(
                room=self.room,
                user=self.outsider
            ).exists()
        )

    def test_invalid_batch_does_not_partially_save_keys(self):
        self.client.force_login(self.employee_one)

        payload = {
            'envelopes': [
                {
                    'user_id': self.employee_two.id,
                    'encrypted_room_key': 'valid-key'
                },
                {
                    'user_id': self.outsider.id,
                    'encrypted_room_key': 'unauthorized-key'
                }
            ]
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type='application/json'
        )

        self.assertEqual(response.status_code, 403)

        self.assertFalse(
            RoomKeyEnvelope.objects.filter(
                room=self.room
            ).exists()
        )

    def test_unauthenticated_user_cannot_access_room_keys(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)