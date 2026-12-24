from django.urls import path

from .views import (
    EmailVerificationResendView,
    EmailVerifyView,
    GoogleSSOLoginView,
    LoginView,
    MicrosoftSSOLoginView,
    OIDCSSOLoginView,
    SSOAuthorizeView,
    SSOCallbackView,
    SSODiscoverView,
    LogoutView,
    MeView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    SignupView,
    TwoFactorDisableView,
    TwoFactorEnableView,
    TwoFactorLoginView,
    TwoFactorSetupView,
)

app_name = "accounts"

urlpatterns = [
    path("signup/", SignupView.as_view(), name="signup"),
    path("login/", LoginView.as_view(), name="login"),
    path("sso/google/", GoogleSSOLoginView.as_view(), name="sso-google"),
    path("sso/microsoft/", MicrosoftSSOLoginView.as_view(), name="sso-microsoft"),
    path("sso/oidc/", OIDCSSOLoginView.as_view(), name="sso-oidc"),
    path("sso/discover/", SSODiscoverView.as_view(), name="sso-discover"),
    path("sso/authorize/", SSOAuthorizeView.as_view(), name="sso-authorize"),
    path("sso/callback/", SSOCallbackView.as_view(), name="sso-callback"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("me/", MeView.as_view(), name="me"),
    path("password/change/", PasswordChangeView.as_view(), name="password-change"),
    path("password-reset/", PasswordResetRequestView.as_view(), name="password-reset"),
    path(
        "password-reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="password-reset-confirm",
    ),
    path("verify-email/", EmailVerifyView.as_view(), name="verify-email"),
    path(
        "verify-email/resend/",
        EmailVerificationResendView.as_view(),
        name="verify-email-resend",
    ),
    path("2fa/login/", TwoFactorLoginView.as_view(), name="two-factor-login"),
    path("2fa/setup/", TwoFactorSetupView.as_view(), name="two-factor-setup"),
    path("2fa/enable/", TwoFactorEnableView.as_view(), name="two-factor-enable"),
    path("2fa/disable/", TwoFactorDisableView.as_view(), name="two-factor-disable"),
]
