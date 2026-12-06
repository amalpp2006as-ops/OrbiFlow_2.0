from django.shortcuts import render, redirect
from django.contrib.auth import login
from rest_framework import generics
from rest_framework.permissions import AllowAny
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework.response import Response

import secrets
from datetime import timedelta

from django.contrib.auth.hashers import make_password, check_password
from django.core.mail import send_mail
from django.utils import timezone

from rest_framework import generics, status
from django.contrib.auth import get_user_model

CUSTOMER_OTP_SESSION_KEY = 'customer_otp_registration'

from .serializers import (
    OwnerRegisterSerializer,
    CustomerRegisterSerializer,
    CustomTokenObtainPairSerializer,
    ForgotPasswordSerializer,
    ChangePasswordSerializer
)


# ==================================
# BUSINESS OWNER REGISTRATION
# ==================================

class OwnerRegisterView(generics.CreateAPIView):
    serializer_class = OwnerRegisterSerializer
    permission_classes = [AllowAny]


# ==================================
# CUSTOMER REGISTRATION
# ==================================

class CustomerRegisterView(generics.GenericAPIView):

    serializer_class = CustomerRegisterSerializer
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):

        action = request.data.get('action')
        User = get_user_model()

        # ==================================
        # SEND CUSTOMER OTP
        # ==================================

        if action == 'send_otp':

            email = str(request.data.get('email', '')).strip().lower()

            if not email or '@' not in email:
                return Response({
                    'success': False,
                    'message': 'Please enter a valid email address.'
                }, status=status.HTTP_400_BAD_REQUEST)

            if User.objects.filter(email__iexact=email).exists():
                return Response({
                    'success': False,
                    'message': 'This email is already registered.'
                }, status=status.HTTP_400_BAD_REQUEST)

            otp = str(secrets.randbelow(900000) + 100000)

            try:
                send_mail(
                    subject='OrbiFlow - Customer Email Verification',
                    message=(
                        f'Your OrbiFlow verification code is: {otp}\n\n'
                        'This OTP is valid for 10 minutes.\n'
                        'Do not share this code with anyone.'
                    ),
                    from_email=None,
                    recipient_list=[email],
                    fail_silently=False
                )

                request.session[CUSTOMER_OTP_SESSION_KEY] = {
                    'email': email,
                    'otp': make_password(otp),
                    'expires_at': (
                        timezone.now() + timedelta(minutes=10)
                    ).isoformat(),
                    'attempts': 0,
                    'verified': False
                }

                return Response({
                    'success': True,
                    'message': 'Verification code sent to your email.'
                })

            except Exception:
                return Response({
                    'success': False,
                    'message': 'Unable to send OTP. Please try again.'
                }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        # ==================================
        # VERIFY CUSTOMER OTP
        # ==================================

        if action == 'verify_otp':

            registration_data = request.session.get(
                CUSTOMER_OTP_SESSION_KEY
            )

            if not registration_data:
                return Response({
                    'success': False,
                    'message': 'Please request an OTP first.'
                }, status=status.HTTP_400_BAD_REQUEST)

            email = str(request.data.get('email', '')).strip().lower()

            if email != registration_data.get('email'):
                return Response({
                    'success': False,
                    'message': 'Email does not match the OTP request.'
                }, status=status.HTTP_400_BAD_REQUEST)

            expiry = timezone.datetime.fromisoformat(
                registration_data['expires_at']
            )

            if timezone.now() > expiry:
                request.session.pop(
                    CUSTOMER_OTP_SESSION_KEY,
                    None
                )

                return Response({
                    'success': False,
                    'message': 'OTP expired. Please request a new OTP.'
                }, status=status.HTTP_400_BAD_REQUEST)

            if registration_data.get('attempts', 0) >= 5:
                request.session.pop(
                    CUSTOMER_OTP_SESSION_KEY,
                    None
                )

                return Response({
                    'success': False,
                    'message': 'Too many incorrect attempts. Please request a new OTP.'
                }, status=status.HTTP_400_BAD_REQUEST)

            otp = str(request.data.get('otp', '')).strip()

            if not check_password(
                otp,
                registration_data['otp']
            ):

                registration_data['attempts'] += 1

                request.session[CUSTOMER_OTP_SESSION_KEY] = registration_data

                return Response({
                    'success': False,
                    'message': 'Incorrect OTP. Please try again.'
                }, status=status.HTTP_400_BAD_REQUEST)

            registration_data['verified'] = True
            registration_data.pop('otp', None)

            request.session[CUSTOMER_OTP_SESSION_KEY] = registration_data

            return Response({
                'success': True,
                'message': 'Email verified successfully.'
            })

        # ==================================
        # CREATE CUSTOMER ACCOUNT
        # ==================================

        if action == 'create_account':

            registration_data = request.session.get(
                CUSTOMER_OTP_SESSION_KEY
            )

            if not registration_data or not registration_data.get('verified'):
                return Response({
                    'success': False,
                    'message': 'Please verify your email before creating your account.'
                }, status=status.HTTP_400_BAD_REQUEST)

            email = str(request.data.get('email', '')).strip().lower()

            if email != registration_data.get('email'):
                return Response({
                    'success': False,
                    'message': 'Please use the verified email address.'
                }, status=status.HTTP_400_BAD_REQUEST)

            serializer = self.get_serializer(data=request.data)

            serializer.is_valid(raise_exception=True)

            user = serializer.save()

            request.session.pop(
                CUSTOMER_OTP_SESSION_KEY,
                None
            )

            return Response({
                'success': True,
                'message': 'Customer account created successfully.',
                'username': user.username,
                'email': user.email
            }, status=status.HTTP_201_CREATED)

        return Response({
            'success': False,
            'message': 'Invalid registration action.'
        }, status=status.HTTP_400_BAD_REQUEST)


# ==================================
# JWT LOGIN
# ==================================

class CustomLoginView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer

    def post(self, request, *args, **kwargs):

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        login(request._request, serializer.user)

        return Response(serializer.validated_data)


# ==================================
# FORGOT PASSWORD
# ==================================

class ForgotPasswordView(generics.GenericAPIView):

    serializer_class = ForgotPasswordSerializer
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):

        serializer = self.get_serializer(
            data=request.data,
            context={'request': request}
        )

        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response({
            'message': 'If an account exists with this email, a password reset link has been sent.'
        })


# ==================================
# CHANGE PASSWORD
# ==================================

class ChangePasswordView(generics.GenericAPIView):

    serializer_class = ChangePasswordSerializer

    def post(self, request, *args, **kwargs):

        serializer = self.get_serializer(
            data=request.data,
            context={'request': request}
        )

        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response({
            "message": "Password changed successfully."
        })


# ==================================
# LOGIN PAGE
# ==================================

def login_page(request):
    return render(request, 'accounts/authentication/login.html')


# ==================================
# REGISTER PAGE
# ==================================

def register_page(request):
    return render(request, 'accounts/authentication/register.html')


# ==================================
# FORGOT PASSWORD PAGE
# ==================================

def forgot_password_page(request):
    return render(request, 'accounts/authentication/forgot_password.html')


# ==================================
# ROLE-BASED DASHBOARD REDIRECTION
# ==================================

def dashboard_redirect(request):

    if not request.user.is_authenticated:
        return redirect('login-page')

    if request.user.role == 'BUSINESS_OWNER':
        return redirect('owner-dashboard')

    elif request.user.role == 'MANAGER':
        return redirect('manager-dashboard')

    elif request.user.role == 'EMPLOYEE':
        return redirect('employee-dashboard')

    elif request.user.role == 'CUSTOMER':
        return redirect('customer-dashboard')

    return redirect('login-page')


