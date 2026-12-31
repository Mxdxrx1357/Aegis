# aegis_generated.V1Api

All URIs are relative to *http://localhost*

Method | HTTP request | Description
------------- | ------------- | -------------
[**v1_auth2fa_disable_create**](V1Api.md#v1_auth2fa_disable_create) | **POST** /api/v1/auth/2fa/disable/ | 
[**v1_auth2fa_enable_create**](V1Api.md#v1_auth2fa_enable_create) | **POST** /api/v1/auth/2fa/enable/ | 
[**v1_auth2fa_login_create**](V1Api.md#v1_auth2fa_login_create) | **POST** /api/v1/auth/2fa/login/ | 
[**v1_auth2fa_setup_create**](V1Api.md#v1_auth2fa_setup_create) | **POST** /api/v1/auth/2fa/setup/ | 
[**v1_auth_login_create**](V1Api.md#v1_auth_login_create) | **POST** /api/v1/auth/login/ | 
[**v1_auth_logout_create**](V1Api.md#v1_auth_logout_create) | **POST** /api/v1/auth/logout/ | 
[**v1_auth_me_retrieve**](V1Api.md#v1_auth_me_retrieve) | **GET** /api/v1/auth/me/ | 
[**v1_auth_password_change_create**](V1Api.md#v1_auth_password_change_create) | **POST** /api/v1/auth/password/change/ | 
[**v1_auth_password_reset_confirm_create**](V1Api.md#v1_auth_password_reset_confirm_create) | **POST** /api/v1/auth/password-reset/confirm/ | 
[**v1_auth_password_reset_create**](V1Api.md#v1_auth_password_reset_create) | **POST** /api/v1/auth/password-reset/ | 
[**v1_auth_sessions_destroy**](V1Api.md#v1_auth_sessions_destroy) | **DELETE** /api/v1/auth/sessions/{session_id}/ | 
[**v1_auth_sessions_retrieve**](V1Api.md#v1_auth_sessions_retrieve) | **GET** /api/v1/auth/sessions/ | 
[**v1_auth_sessions_revoke_others_create**](V1Api.md#v1_auth_sessions_revoke_others_create) | **POST** /api/v1/auth/sessions/revoke-others/ | 
[**v1_auth_sessions_stream_retrieve**](V1Api.md#v1_auth_sessions_stream_retrieve) | **GET** /api/v1/auth/sessions/stream/ | 
[**v1_auth_signup_create**](V1Api.md#v1_auth_signup_create) | **POST** /api/v1/auth/signup/ | 
[**v1_auth_sso_authorize_retrieve**](V1Api.md#v1_auth_sso_authorize_retrieve) | **GET** /api/v1/auth/sso/authorize/ | 
[**v1_auth_sso_callback_create**](V1Api.md#v1_auth_sso_callback_create) | **POST** /api/v1/auth/sso/callback/ | 
[**v1_auth_sso_discover_retrieve**](V1Api.md#v1_auth_sso_discover_retrieve) | **GET** /api/v1/auth/sso/discover/ | 
[**v1_auth_sso_google_create**](V1Api.md#v1_auth_sso_google_create) | **POST** /api/v1/auth/sso/google/ | 
[**v1_auth_sso_microsoft_create**](V1Api.md#v1_auth_sso_microsoft_create) | **POST** /api/v1/auth/sso/microsoft/ | 
[**v1_auth_sso_oidc_create**](V1Api.md#v1_auth_sso_oidc_create) | **POST** /api/v1/auth/sso/oidc/ | 
[**v1_auth_verify_email_create**](V1Api.md#v1_auth_verify_email_create) | **POST** /api/v1/auth/verify-email/ | 
[**v1_auth_verify_email_resend_create**](V1Api.md#v1_auth_verify_email_resend_create) | **POST** /api/v1/auth/verify-email/resend/ | 
[**v1_instruments_candles_retrieve**](V1Api.md#v1_instruments_candles_retrieve) | **GET** /api/v1/instruments/{id}/candles/ | 
[**v1_instruments_corporate_actions_list**](V1Api.md#v1_instruments_corporate_actions_list) | **GET** /api/v1/instruments/{id}/corporate-actions/ | 
[**v1_instruments_list**](V1Api.md#v1_instruments_list) | **GET** /api/v1/instruments/ | 
[**v1_instruments_prices_retrieve**](V1Api.md#v1_instruments_prices_retrieve) | **GET** /api/v1/instruments/prices/ | 
[**v1_instruments_prices_stream_retrieve**](V1Api.md#v1_instruments_prices_stream_retrieve) | **GET** /api/v1/instruments/prices/stream/ | 
[**v1_instruments_quality_incidents_mute_create**](V1Api.md#v1_instruments_quality_incidents_mute_create) | **POST** /api/v1/instruments/quality/incidents/{id}/mute/ | 
[**v1_instruments_quality_incidents_resolve_create**](V1Api.md#v1_instruments_quality_incidents_resolve_create) | **POST** /api/v1/instruments/quality/incidents/{id}/resolve/ | 
[**v1_instruments_quality_incidents_retrieve**](V1Api.md#v1_instruments_quality_incidents_retrieve) | **GET** /api/v1/instruments/quality/incidents/ | 
[**v1_instruments_quality_retrieve**](V1Api.md#v1_instruments_quality_retrieve) | **GET** /api/v1/instruments/quality/ | 
[**v1_instruments_quality_retrieve2**](V1Api.md#v1_instruments_quality_retrieve2) | **GET** /api/v1/instruments/{id}/quality/ | 
[**v1_instruments_retrieve**](V1Api.md#v1_instruments_retrieve) | **GET** /api/v1/instruments/{id}/ | 
[**v1_public_reports_retrieve**](V1Api.md#v1_public_reports_retrieve) | **GET** /api/v1/public/reports/{token}/ | 
[**v1_strategy_templates_retrieve**](V1Api.md#v1_strategy_templates_retrieve) | **GET** /api/v1/strategy-templates/ | 
[**v1_workspaces_alerts_acknowledge_create**](V1Api.md#v1_workspaces_alerts_acknowledge_create) | **POST** /api/v1/workspaces/{workspace_id}/alerts/{alert_id}/acknowledge/ | 
[**v1_workspaces_alerts_assign_create**](V1Api.md#v1_workspaces_alerts_assign_create) | **POST** /api/v1/workspaces/{workspace_id}/alerts/{alert_id}/assign/ | 
[**v1_workspaces_alerts_inbox_retrieve**](V1Api.md#v1_workspaces_alerts_inbox_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/alerts/inbox/ | 
[**v1_workspaces_alerts_read_all_create**](V1Api.md#v1_workspaces_alerts_read_all_create) | **POST** /api/v1/workspaces/{workspace_id}/alerts/read-all/ | 
[**v1_workspaces_alerts_read_create**](V1Api.md#v1_workspaces_alerts_read_create) | **POST** /api/v1/workspaces/{workspace_id}/alerts/{alert_id}/read/ | 
[**v1_workspaces_alerts_resolve_create**](V1Api.md#v1_workspaces_alerts_resolve_create) | **POST** /api/v1/workspaces/{workspace_id}/alerts/{alert_id}/resolve/ | 
[**v1_workspaces_alerts_retrieve**](V1Api.md#v1_workspaces_alerts_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/alerts/ | 
[**v1_workspaces_alerts_snooze_create**](V1Api.md#v1_workspaces_alerts_snooze_create) | **POST** /api/v1/workspaces/{workspace_id}/alerts/{alert_id}/snooze/ | 
[**v1_workspaces_anomalies_retrieve**](V1Api.md#v1_workspaces_anomalies_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/anomalies/ | 
[**v1_workspaces_api_tokens_create**](V1Api.md#v1_workspaces_api_tokens_create) | **POST** /api/v1/workspaces/{workspace_id}/api-tokens/ | 
[**v1_workspaces_api_tokens_partial_update**](V1Api.md#v1_workspaces_api_tokens_partial_update) | **PATCH** /api/v1/workspaces/{workspace_id}/api-tokens/{token_id}/ | 
[**v1_workspaces_api_tokens_retrieve**](V1Api.md#v1_workspaces_api_tokens_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/api-tokens/ | 
[**v1_workspaces_api_tokens_revoke_create**](V1Api.md#v1_workspaces_api_tokens_revoke_create) | **POST** /api/v1/workspaces/{workspace_id}/api-tokens/{token_id}/revoke/ | 
[**v1_workspaces_audit_export_retrieve**](V1Api.md#v1_workspaces_audit_export_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/audit/export/ | 
[**v1_workspaces_audit_retrieve**](V1Api.md#v1_workspaces_audit_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/audit/ | 
[**v1_workspaces_backtests_candle_range_retrieve**](V1Api.md#v1_workspaces_backtests_candle_range_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/backtests/candle-range/ | 
[**v1_workspaces_backtests_compare_retrieve**](V1Api.md#v1_workspaces_backtests_compare_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/backtests/compare/ | 
[**v1_workspaces_backtests_create**](V1Api.md#v1_workspaces_backtests_create) | **POST** /api/v1/workspaces/{workspace_id}/backtests/ | 
[**v1_workspaces_backtests_data_quality_retrieve**](V1Api.md#v1_workspaces_backtests_data_quality_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/backtests/data-quality/ | 
[**v1_workspaces_backtests_experiments_attach_create**](V1Api.md#v1_workspaces_backtests_experiments_attach_create) | **POST** /api/v1/workspaces/{workspace_id}/backtests/experiments/{experiment_id}/attach/ | 
[**v1_workspaces_backtests_experiments_create**](V1Api.md#v1_workspaces_backtests_experiments_create) | **POST** /api/v1/workspaces/{workspace_id}/backtests/experiments/ | 
[**v1_workspaces_backtests_experiments_export_retrieve**](V1Api.md#v1_workspaces_backtests_experiments_export_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/backtests/experiments/{experiment_id}/export/ | 
[**v1_workspaces_backtests_experiments_pre_register_create**](V1Api.md#v1_workspaces_backtests_experiments_pre_register_create) | **POST** /api/v1/workspaces/{workspace_id}/backtests/experiments/pre-register/ | 
[**v1_workspaces_backtests_experiments_retrieve**](V1Api.md#v1_workspaces_backtests_experiments_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/backtests/experiments/ | 
[**v1_workspaces_backtests_experiments_retrieve2**](V1Api.md#v1_workspaces_backtests_experiments_retrieve2) | **GET** /api/v1/workspaces/{workspace_id}/backtests/experiments/{experiment_id}/ | 
[**v1_workspaces_backtests_experiments_verifications_retrieve**](V1Api.md#v1_workspaces_backtests_experiments_verifications_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/backtests/experiments/{experiment_id}/verifications/ | 
[**v1_workspaces_backtests_experiments_verify_create**](V1Api.md#v1_workspaces_backtests_experiments_verify_create) | **POST** /api/v1/workspaces/{workspace_id}/backtests/experiments/{experiment_id}/verify/ | 
[**v1_workspaces_backtests_portfolio_create**](V1Api.md#v1_workspaces_backtests_portfolio_create) | **POST** /api/v1/workspaces/{workspace_id}/backtests/portfolio/ | 
[**v1_workspaces_backtests_portfolio_retrieve**](V1Api.md#v1_workspaces_backtests_portfolio_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/backtests/portfolio/ | 
[**v1_workspaces_backtests_portfolio_retrieve2**](V1Api.md#v1_workspaces_backtests_portfolio_retrieve2) | **GET** /api/v1/workspaces/{workspace_id}/backtests/portfolio/{portfolio_id}/ | 
[**v1_workspaces_backtests_replay_retrieve**](V1Api.md#v1_workspaces_backtests_replay_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/backtests/{run_id}/replay/ | 
[**v1_workspaces_backtests_retrieve**](V1Api.md#v1_workspaces_backtests_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/backtests/ | 
[**v1_workspaces_backtests_retrieve2**](V1Api.md#v1_workspaces_backtests_retrieve2) | **GET** /api/v1/workspaces/{workspace_id}/backtests/{run_id}/ | 
[**v1_workspaces_backtests_sweeps_create**](V1Api.md#v1_workspaces_backtests_sweeps_create) | **POST** /api/v1/workspaces/{workspace_id}/backtests/sweeps/ | 
[**v1_workspaces_backtests_sweeps_retrieve**](V1Api.md#v1_workspaces_backtests_sweeps_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/backtests/sweeps/ | 
[**v1_workspaces_backtests_sweeps_retrieve2**](V1Api.md#v1_workspaces_backtests_sweeps_retrieve2) | **GET** /api/v1/workspaces/{workspace_id}/backtests/sweeps/{batch_id}/ | 
[**v1_workspaces_backtests_trades_csv_retrieve**](V1Api.md#v1_workspaces_backtests_trades_csv_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/backtests/{run_id}/trades.csv/ | 
[**v1_workspaces_backtests_verify_create**](V1Api.md#v1_workspaces_backtests_verify_create) | **POST** /api/v1/workspaces/{workspace_id}/backtests/{run_id}/verify/ | 
[**v1_workspaces_billing_create**](V1Api.md#v1_workspaces_billing_create) | **POST** /api/v1/workspaces/{workspace_id}/billing/ | 
[**v1_workspaces_billing_retrieve**](V1Api.md#v1_workspaces_billing_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/billing/ | 
[**v1_workspaces_brokers_account_retrieve**](V1Api.md#v1_workspaces_brokers_account_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/account/ | 
[**v1_workspaces_brokers_create**](V1Api.md#v1_workspaces_brokers_create) | **POST** /api/v1/workspaces/{workspace_id}/brokers/ | 
[**v1_workspaces_brokers_disable_create**](V1Api.md#v1_workspaces_brokers_disable_create) | **POST** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/disable/ | 
[**v1_workspaces_brokers_incidents_create**](V1Api.md#v1_workspaces_brokers_incidents_create) | **POST** /api/v1/workspaces/{workspace_id}/brokers/incidents/{incident_id}/{action}/ | 
[**v1_workspaces_brokers_incidents_retrieve**](V1Api.md#v1_workspaces_brokers_incidents_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/brokers/incidents/ | 
[**v1_workspaces_brokers_incidents_retrieve2**](V1Api.md#v1_workspaces_brokers_incidents_retrieve2) | **GET** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/incidents/ | 
[**v1_workspaces_brokers_kill_switch_create**](V1Api.md#v1_workspaces_brokers_kill_switch_create) | **POST** /api/v1/workspaces/{workspace_id}/brokers/kill-switch/ | 
[**v1_workspaces_brokers_kill_switch_drill_retrieve**](V1Api.md#v1_workspaces_brokers_kill_switch_drill_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/brokers/kill-switch/drill/ | 
[**v1_workspaces_brokers_kill_switch_retrieve**](V1Api.md#v1_workspaces_brokers_kill_switch_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/brokers/kill-switch/ | 
[**v1_workspaces_brokers_live_approval_create**](V1Api.md#v1_workspaces_brokers_live_approval_create) | **POST** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/live-approval/{action}/ | 
[**v1_workspaces_brokers_orders_cancel_create**](V1Api.md#v1_workspaces_brokers_orders_cancel_create) | **POST** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/orders/{order_id}/cancel/ | 
[**v1_workspaces_brokers_orders_create**](V1Api.md#v1_workspaces_brokers_orders_create) | **POST** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/orders/ | 
[**v1_workspaces_brokers_orders_retrieve**](V1Api.md#v1_workspaces_brokers_orders_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/orders/ | 
[**v1_workspaces_brokers_orders_sync_create**](V1Api.md#v1_workspaces_brokers_orders_sync_create) | **POST** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/orders/sync/ | 
[**v1_workspaces_brokers_partial_update**](V1Api.md#v1_workspaces_brokers_partial_update) | **PATCH** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/ | 
[**v1_workspaces_brokers_promotion_checklist_retrieve**](V1Api.md#v1_workspaces_brokers_promotion_checklist_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/promotion-checklist/ | 
[**v1_workspaces_brokers_reconciliation_create**](V1Api.md#v1_workspaces_brokers_reconciliation_create) | **POST** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/reconciliation/ | 
[**v1_workspaces_brokers_reconciliation_retrieve**](V1Api.md#v1_workspaces_brokers_reconciliation_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/reconciliation/ | 
[**v1_workspaces_brokers_retrieve**](V1Api.md#v1_workspaces_brokers_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/brokers/ | 
[**v1_workspaces_brokers_retrieve2**](V1Api.md#v1_workspaces_brokers_retrieve2) | **GET** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/ | 
[**v1_workspaces_brokers_strategies_create**](V1Api.md#v1_workspaces_brokers_strategies_create) | **POST** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/strategies/ | 
[**v1_workspaces_brokers_strategies_destroy**](V1Api.md#v1_workspaces_brokers_strategies_destroy) | **DELETE** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/strategies/{link_id}/ | 
[**v1_workspaces_brokers_strategies_partial_update**](V1Api.md#v1_workspaces_brokers_strategies_partial_update) | **PATCH** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/strategies/{link_id}/ | 
[**v1_workspaces_brokers_strategies_retrieve**](V1Api.md#v1_workspaces_brokers_strategies_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/strategies/ | 
[**v1_workspaces_brokers_strategy_links_performance_retrieve**](V1Api.md#v1_workspaces_brokers_strategy_links_performance_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/brokers/strategy-links/{link_id}/performance/ | 
[**v1_workspaces_brokers_strategy_links_readiness_retrieve**](V1Api.md#v1_workspaces_brokers_strategy_links_readiness_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/brokers/strategy-links/{link_id}/readiness/ | 
[**v1_workspaces_brokers_stream_retrieve**](V1Api.md#v1_workspaces_brokers_stream_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/stream/ | 
[**v1_workspaces_brokers_verify_create**](V1Api.md#v1_workspaces_brokers_verify_create) | **POST** /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/verify/ | 
[**v1_workspaces_comments_create**](V1Api.md#v1_workspaces_comments_create) | **POST** /api/v1/workspaces/{workspace_id}/comments/ | 
[**v1_workspaces_comments_destroy**](V1Api.md#v1_workspaces_comments_destroy) | **DELETE** /api/v1/workspaces/{workspace_id}/comments/{comment_id}/ | 
[**v1_workspaces_comments_retrieve**](V1Api.md#v1_workspaces_comments_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/comments/ | 
[**v1_workspaces_create**](V1Api.md#v1_workspaces_create) | **POST** /api/v1/workspaces/ | 
[**v1_workspaces_invitations_accept_create**](V1Api.md#v1_workspaces_invitations_accept_create) | **POST** /api/v1/workspaces/invitations/accept/ | 
[**v1_workspaces_invitations_create**](V1Api.md#v1_workspaces_invitations_create) | **POST** /api/v1/workspaces/{workspace_id}/invitations/ | 
[**v1_workspaces_invitations_destroy**](V1Api.md#v1_workspaces_invitations_destroy) | **DELETE** /api/v1/workspaces/{workspace_id}/invitations/{invitation_id}/ | 
[**v1_workspaces_invitations_lookup_retrieve**](V1Api.md#v1_workspaces_invitations_lookup_retrieve) | **GET** /api/v1/workspaces/invitations/lookup/ | 
[**v1_workspaces_invitations_retrieve**](V1Api.md#v1_workspaces_invitations_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/invitations/ | 
[**v1_workspaces_members_destroy**](V1Api.md#v1_workspaces_members_destroy) | **DELETE** /api/v1/workspaces/{workspace_id}/members/{membership_id}/ | 
[**v1_workspaces_members_partial_update**](V1Api.md#v1_workspaces_members_partial_update) | **PATCH** /api/v1/workspaces/{workspace_id}/members/{membership_id}/ | 
[**v1_workspaces_members_retrieve**](V1Api.md#v1_workspaces_members_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/members/ | 
[**v1_workspaces_notifications_deliveries_retrieve**](V1Api.md#v1_workspaces_notifications_deliveries_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/notifications/deliveries/ | 
[**v1_workspaces_notifications_partial_update**](V1Api.md#v1_workspaces_notifications_partial_update) | **PATCH** /api/v1/workspaces/{workspace_id}/notifications/ | 
[**v1_workspaces_notifications_retrieve**](V1Api.md#v1_workspaces_notifications_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/notifications/ | 
[**v1_workspaces_notifications_test_create**](V1Api.md#v1_workspaces_notifications_test_create) | **POST** /api/v1/workspaces/{workspace_id}/notifications/test/ | 
[**v1_workspaces_paper_accounts_archive_create**](V1Api.md#v1_workspaces_paper_accounts_archive_create) | **POST** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/archive/ | 
[**v1_workspaces_paper_accounts_cash_adjustment_create**](V1Api.md#v1_workspaces_paper_accounts_cash_adjustment_create) | **POST** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/cash-adjustment/ | 
[**v1_workspaces_paper_accounts_clone_create**](V1Api.md#v1_workspaces_paper_accounts_clone_create) | **POST** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/clone/ | 
[**v1_workspaces_paper_accounts_control_create**](V1Api.md#v1_workspaces_paper_accounts_control_create) | **POST** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/control/ | 
[**v1_workspaces_paper_accounts_control_retrieve**](V1Api.md#v1_workspaces_paper_accounts_control_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/control/ | 
[**v1_workspaces_paper_accounts_create**](V1Api.md#v1_workspaces_paper_accounts_create) | **POST** /api/v1/workspaces/{workspace_id}/paper/accounts/ | 
[**v1_workspaces_paper_accounts_equity_history_retrieve**](V1Api.md#v1_workspaces_paper_accounts_equity_history_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/equity-history/ | 
[**v1_workspaces_paper_accounts_ledger_retrieve**](V1Api.md#v1_workspaces_paper_accounts_ledger_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/ledger/ | 
[**v1_workspaces_paper_accounts_orders_cancel_create**](V1Api.md#v1_workspaces_paper_accounts_orders_cancel_create) | **POST** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/orders/{order_id}/cancel/ | 
[**v1_workspaces_paper_accounts_orders_create**](V1Api.md#v1_workspaces_paper_accounts_orders_create) | **POST** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/orders/ | 
[**v1_workspaces_paper_accounts_orders_retrieve**](V1Api.md#v1_workspaces_paper_accounts_orders_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/orders/ | 
[**v1_workspaces_paper_accounts_orders_retrieve2**](V1Api.md#v1_workspaces_paper_accounts_orders_retrieve2) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/orders/{order_id}/ | 
[**v1_workspaces_paper_accounts_partial_update**](V1Api.md#v1_workspaces_paper_accounts_partial_update) | **PATCH** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/ | 
[**v1_workspaces_paper_accounts_reconciliation_retrieve**](V1Api.md#v1_workspaces_paper_accounts_reconciliation_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/reconciliation/ | 
[**v1_workspaces_paper_accounts_reset_create**](V1Api.md#v1_workspaces_paper_accounts_reset_create) | **POST** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/reset/ | 
[**v1_workspaces_paper_accounts_retrieve**](V1Api.md#v1_workspaces_paper_accounts_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/ | 
[**v1_workspaces_paper_accounts_retrieve2**](V1Api.md#v1_workspaces_paper_accounts_retrieve2) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/ | 
[**v1_workspaces_paper_accounts_risk_retrieve**](V1Api.md#v1_workspaces_paper_accounts_risk_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/risk/ | 
[**v1_workspaces_paper_accounts_strategies_create**](V1Api.md#v1_workspaces_paper_accounts_strategies_create) | **POST** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/ | 
[**v1_workspaces_paper_accounts_strategies_destroy**](V1Api.md#v1_workspaces_paper_accounts_strategies_destroy) | **DELETE** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/{link_id}/ | 
[**v1_workspaces_paper_accounts_strategies_partial_update**](V1Api.md#v1_workspaces_paper_accounts_strategies_partial_update) | **PATCH** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/{link_id}/ | 
[**v1_workspaces_paper_accounts_strategies_performance_retrieve**](V1Api.md#v1_workspaces_paper_accounts_strategies_performance_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/{link_id}/performance/ | 
[**v1_workspaces_paper_accounts_strategies_retrieve**](V1Api.md#v1_workspaces_paper_accounts_strategies_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/ | 
[**v1_workspaces_paper_accounts_strategies_retrieve2**](V1Api.md#v1_workspaces_paper_accounts_strategies_retrieve2) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/{link_id}/ | 
[**v1_workspaces_paper_accounts_stream_retrieve**](V1Api.md#v1_workspaces_paper_accounts_stream_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/stream/ | 
[**v1_workspaces_paper_accounts_tax_lots_export_retrieve**](V1Api.md#v1_workspaces_paper_accounts_tax_lots_export_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/tax-lots/export/ | 
[**v1_workspaces_paper_accounts_tax_lots_retrieve**](V1Api.md#v1_workspaces_paper_accounts_tax_lots_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/tax-lots/ | 
[**v1_workspaces_paper_attribution_retrieve**](V1Api.md#v1_workspaces_paper_attribution_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/attribution/ | 
[**v1_workspaces_paper_bulk_control_create**](V1Api.md#v1_workspaces_paper_bulk_control_create) | **POST** /api/v1/workspaces/{workspace_id}/paper/bulk-control/ | 
[**v1_workspaces_paper_control_create**](V1Api.md#v1_workspaces_paper_control_create) | **POST** /api/v1/workspaces/{workspace_id}/paper/control/ | 
[**v1_workspaces_paper_control_retrieve**](V1Api.md#v1_workspaces_paper_control_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/control/ | 
[**v1_workspaces_paper_execution_anomalies_retrieve**](V1Api.md#v1_workspaces_paper_execution_anomalies_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/execution-anomalies/ | 
[**v1_workspaces_paper_incidents_retrieve**](V1Api.md#v1_workspaces_paper_incidents_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/incidents/ | 
[**v1_workspaces_paper_operations_status_retrieve**](V1Api.md#v1_workspaces_paper_operations_status_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/operations/status/ | 
[**v1_workspaces_paper_portfolio_optimize_create**](V1Api.md#v1_workspaces_paper_portfolio_optimize_create) | **POST** /api/v1/workspaces/{workspace_id}/paper/portfolio/optimize/ | 
[**v1_workspaces_paper_portfolio_partial_update**](V1Api.md#v1_workspaces_paper_portfolio_partial_update) | **PATCH** /api/v1/workspaces/{workspace_id}/paper/portfolio/ | 
[**v1_workspaces_paper_portfolio_retrieve**](V1Api.md#v1_workspaces_paper_portfolio_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/portfolio/ | 
[**v1_workspaces_paper_portfolio_risk_retrieve**](V1Api.md#v1_workspaces_paper_portfolio_risk_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/portfolio/risk/ | 
[**v1_workspaces_paper_portfolio_simulate_create**](V1Api.md#v1_workspaces_paper_portfolio_simulate_create) | **POST** /api/v1/workspaces/{workspace_id}/paper/portfolio/simulate/ | 
[**v1_workspaces_paper_risk_decisions_retrieve**](V1Api.md#v1_workspaces_paper_risk_decisions_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/paper/risk-decisions/ | 
[**v1_workspaces_reports_create**](V1Api.md#v1_workspaces_reports_create) | **POST** /api/v1/workspaces/{workspace_id}/reports/ | 
[**v1_workspaces_reports_destroy**](V1Api.md#v1_workspaces_reports_destroy) | **DELETE** /api/v1/workspaces/{workspace_id}/reports/{report_id}/ | 
[**v1_workspaces_reports_export_retrieve**](V1Api.md#v1_workspaces_reports_export_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/reports/export/{section}/ | 
[**v1_workspaces_reports_partial_update**](V1Api.md#v1_workspaces_reports_partial_update) | **PATCH** /api/v1/workspaces/{workspace_id}/reports/{report_id}/ | 
[**v1_workspaces_reports_retrieve**](V1Api.md#v1_workspaces_reports_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/reports/ | 
[**v1_workspaces_reports_retrieve2**](V1Api.md#v1_workspaces_reports_retrieve2) | **GET** /api/v1/workspaces/{workspace_id}/reports/{report_id}/ | 
[**v1_workspaces_reports_run_create**](V1Api.md#v1_workspaces_reports_run_create) | **POST** /api/v1/workspaces/{workspace_id}/reports/{report_id}/run/ | 
[**v1_workspaces_retrieve**](V1Api.md#v1_workspaces_retrieve) | **GET** /api/v1/workspaces/ | 
[**v1_workspaces_roles_retrieve**](V1Api.md#v1_workspaces_roles_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/roles/ | 
[**v1_workspaces_runner_health_retrieve**](V1Api.md#v1_workspaces_runner_health_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/runner-health/ | 
[**v1_workspaces_scheduled_jobs_acknowledge_create**](V1Api.md#v1_workspaces_scheduled_jobs_acknowledge_create) | **POST** /api/v1/workspaces/{workspace_id}/scheduled-jobs/{job_name}/acknowledge/ | 
[**v1_workspaces_secrets_rotate_create**](V1Api.md#v1_workspaces_secrets_rotate_create) | **POST** /api/v1/workspaces/{workspace_id}/secrets/rotate/ | 
[**v1_workspaces_secrets_rotate_retrieve**](V1Api.md#v1_workspaces_secrets_rotate_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/secrets/rotate/ | 
[**v1_workspaces_share_links_create**](V1Api.md#v1_workspaces_share_links_create) | **POST** /api/v1/workspaces/{workspace_id}/share-links/ | 
[**v1_workspaces_share_links_destroy**](V1Api.md#v1_workspaces_share_links_destroy) | **DELETE** /api/v1/workspaces/{workspace_id}/share-links/{link_id}/ | 
[**v1_workspaces_share_links_retrieve**](V1Api.md#v1_workspaces_share_links_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/share-links/ | 
[**v1_workspaces_sso_partial_update**](V1Api.md#v1_workspaces_sso_partial_update) | **PATCH** /api/v1/workspaces/{workspace_id}/sso/ | 
[**v1_workspaces_sso_retrieve**](V1Api.md#v1_workspaces_sso_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/sso/ | 
[**v1_workspaces_strategies_check_code_create**](V1Api.md#v1_workspaces_strategies_check_code_create) | **POST** /api/v1/workspaces/{workspace_id}/strategies/check-code/ | 
[**v1_workspaces_strategies_create**](V1Api.md#v1_workspaces_strategies_create) | **POST** /api/v1/workspaces/{workspace_id}/strategies/ | 
[**v1_workspaces_strategies_from_template_create**](V1Api.md#v1_workspaces_strategies_from_template_create) | **POST** /api/v1/workspaces/{workspace_id}/strategies/from-template/ | 
[**v1_workspaces_strategies_retrieve**](V1Api.md#v1_workspaces_strategies_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/strategies/ | 
[**v1_workspaces_strategies_retrieve2**](V1Api.md#v1_workspaces_strategies_retrieve2) | **GET** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/ | 
[**v1_workspaces_strategies_share_create**](V1Api.md#v1_workspaces_strategies_share_create) | **POST** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/share/ | 
[**v1_workspaces_strategies_versions_create**](V1Api.md#v1_workspaces_strategies_versions_create) | **POST** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/ | 
[**v1_workspaces_strategies_versions_diff_retrieve**](V1Api.md#v1_workspaces_strategies_versions_diff_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/diff/ | 
[**v1_workspaces_strategies_versions_live_approval_approve_create**](V1Api.md#v1_workspaces_strategies_versions_live_approval_approve_create) | **POST** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/live-approval/approve/ | 
[**v1_workspaces_strategies_versions_live_approval_reject_create**](V1Api.md#v1_workspaces_strategies_versions_live_approval_reject_create) | **POST** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/live-approval/reject/ | 
[**v1_workspaces_strategies_versions_live_approval_request_create**](V1Api.md#v1_workspaces_strategies_versions_live_approval_request_create) | **POST** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/live-approval/request/ | 
[**v1_workspaces_strategies_versions_live_approval_stream_retrieve**](V1Api.md#v1_workspaces_strategies_versions_live_approval_stream_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/live-approval/stream/ | 
[**v1_workspaces_strategies_versions_parameters_retrieve**](V1Api.md#v1_workspaces_strategies_versions_parameters_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/parameters/ | 
[**v1_workspaces_strategies_versions_retrieve**](V1Api.md#v1_workspaces_strategies_versions_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/ | 
[**v1_workspaces_strategies_versions_retrieve2**](V1Api.md#v1_workspaces_strategies_versions_retrieve2) | **GET** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/ | 
[**v1_workspaces_strategies_versions_rollback_create**](V1Api.md#v1_workspaces_strategies_versions_rollback_create) | **POST** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/rollback/ | 
[**v1_workspaces_strategies_versions_rollback_retrieve**](V1Api.md#v1_workspaces_strategies_versions_rollback_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/rollback/ | 
[**v1_workspaces_strategies_versions_run_create**](V1Api.md#v1_workspaces_strategies_versions_run_create) | **POST** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/run/ | 
[**v1_workspaces_strategies_versions_runs_retrieve**](V1Api.md#v1_workspaces_strategies_versions_runs_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/runs/ | 
[**v1_workspaces_strategies_versions_state_destroy**](V1Api.md#v1_workspaces_strategies_versions_state_destroy) | **DELETE** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/state/ | 
[**v1_workspaces_strategies_versions_state_retrieve**](V1Api.md#v1_workspaces_strategies_versions_state_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/state/ | 
[**v1_workspaces_system_health_retrieve**](V1Api.md#v1_workspaces_system_health_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/system-health/ | 
[**v1_workspaces_usage_partial_update**](V1Api.md#v1_workspaces_usage_partial_update) | **PATCH** /api/v1/workspaces/{workspace_id}/usage/ | 
[**v1_workspaces_usage_retrieve**](V1Api.md#v1_workspaces_usage_retrieve) | **GET** /api/v1/workspaces/{workspace_id}/usage/ | 


# **v1_auth2fa_disable_create**
> v1_auth2fa_disable_create()

Disable two-factor login after checking the password.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth2fa_disable_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth2fa_disable_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth2fa_enable_create**
> v1_auth2fa_enable_create()

Confirm a TOTP code and enable two-factor login.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth2fa_enable_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth2fa_enable_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth2fa_login_create**
> v1_auth2fa_login_create()

Complete a login with a TOTP code or recovery code.

### Example


```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)


# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth2fa_login_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth2fa_login_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

No authorization required

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth2fa_setup_create**
> v1_auth2fa_setup_create()

Start two-factor setup and return the shared secret.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth2fa_setup_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth2fa_setup_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_login_create**
> v1_auth_login_create()

Start a session with email and password.

### Example


```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)


# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_login_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_login_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

No authorization required

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_logout_create**
> v1_auth_logout_create()

End the current session.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_logout_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_logout_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_me_retrieve**
> v1_auth_me_retrieve()

Return the signed-in user.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_me_retrieve()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_me_retrieve: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_password_change_create**
> v1_auth_password_change_create()

Change the signed-in user's password and keep the session.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_password_change_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_password_change_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_password_reset_confirm_create**
> v1_auth_password_reset_confirm_create()

Set a new password from a reset link token.

### Example


```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)


# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_password_reset_confirm_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_password_reset_confirm_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

No authorization required

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_password_reset_create**
> v1_auth_password_reset_create()

Send a password reset link when the email belongs to an active user.

### Example


```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)


# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_password_reset_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_password_reset_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

No authorization required

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_sessions_destroy**
> v1_auth_sessions_destroy(session_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    session_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_auth_sessions_destroy(session_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_sessions_destroy: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **session_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**204** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_sessions_retrieve**
> v1_auth_sessions_retrieve()

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_sessions_retrieve()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_sessions_retrieve: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_sessions_revoke_others_create**
> v1_auth_sessions_revoke_others_create()

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_sessions_revoke_others_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_sessions_revoke_others_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_sessions_stream_retrieve**
> v1_auth_sessions_stream_retrieve()

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_sessions_stream_retrieve()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_sessions_stream_retrieve: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_signup_create**
> v1_auth_signup_create()

Create an account and sign the user in.

### Example


```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)


# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_signup_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_signup_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

No authorization required

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_sso_authorize_retrieve**
> v1_auth_sso_authorize_retrieve()

Return the identity provider authorization URL for workspace SSO.

### Example


```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)


# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_sso_authorize_retrieve()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_sso_authorize_retrieve: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

No authorization required

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_sso_callback_create**
> v1_auth_sso_callback_create()

Complete an authorization-code SSO login from a signed state.

### Example


```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)


# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_sso_callback_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_sso_callback_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

No authorization required

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_sso_discover_retrieve**
> v1_auth_sso_discover_retrieve()

Return workspace SSO providers that match an email domain.

### Example


```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)


# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_sso_discover_retrieve()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_sso_discover_retrieve: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

No authorization required

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_sso_google_create**
> v1_auth_sso_google_create()

Sign in with a verified Google ID token.

### Example


```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)


# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_sso_google_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_sso_google_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

No authorization required

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_sso_microsoft_create**
> v1_auth_sso_microsoft_create()

Sign in with a Microsoft or generic OpenID Connect token or code.

### Example


```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)


# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_sso_microsoft_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_sso_microsoft_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

No authorization required

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_sso_oidc_create**
> v1_auth_sso_oidc_create()

Sign in with a Microsoft or generic OpenID Connect token or code.

### Example


```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)


# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_sso_oidc_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_sso_oidc_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

No authorization required

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_verify_email_create**
> v1_auth_verify_email_create()

Verify an email address from the emailed token.

### Example


```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)


# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_verify_email_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_verify_email_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

No authorization required

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_auth_verify_email_resend_create**
> v1_auth_verify_email_resend_create()

Send a new verification email to the signed-in user.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_auth_verify_email_resend_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_auth_verify_email_resend_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_instruments_candles_retrieve**
> v1_instruments_candles_retrieve(id)

Return historical candles for one instrument.

Query parameters: ``timeframe`` (required), ``start`` and ``end`` (ISO 8601
with timezone offset), ``limit`` (default 500, maximum 1000), ``latest``
(truthy to keep the newest candles in the window instead of the oldest)
and ``refresh`` (truthy to first pull the newest closed bars from the
market data provider; throttled per instrument and timeframe, and provider
failures never fail the read). Candles are returned oldest first. The
``X-Aegis-Candle-Status`` response header reports the refresh outcome:
``refreshed``, ``throttled``, ``timeframe``, ``unsupported`` or ``error``.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_instruments_candles_retrieve(id)
    except Exception as e:
        print("Exception when calling V1Api->v1_instruments_candles_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_instruments_corporate_actions_list**
> PaginatedCorporateActionList v1_instruments_corporate_actions_list(id, page=page)

List corporate actions for one instrument, oldest ex-date first.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.models.paginated_corporate_action_list import PaginatedCorporateActionList
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    page = 56 # int | A page number within the paginated result set. (optional)

    try:
        api_response = api_instance.v1_instruments_corporate_actions_list(id, page=page)
        print("The response of V1Api->v1_instruments_corporate_actions_list:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling V1Api->v1_instruments_corporate_actions_list: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **id** | **UUID**|  | 
 **page** | **int**| A page number within the paginated result set. | [optional] 

### Return type

[**PaginatedCorporateActionList**](PaginatedCorporateActionList.md)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** |  |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_instruments_list**
> PaginatedInstrumentList v1_instruments_list(page=page)

List instruments. Shared market data: any signed-in user can read it.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.models.paginated_instrument_list import PaginatedInstrumentList
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    page = 56 # int | A page number within the paginated result set. (optional)

    try:
        api_response = api_instance.v1_instruments_list(page=page)
        print("The response of V1Api->v1_instruments_list:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling V1Api->v1_instruments_list: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **page** | **int**| A page number within the paginated result set. | [optional] 

### Return type

[**PaginatedInstrumentList**](PaginatedInstrumentList.md)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** |  |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_instruments_prices_retrieve**
> v1_instruments_prices_retrieve()

Return the latest cached live price for one or more symbols.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_instruments_prices_retrieve()
    except Exception as e:
        print("Exception when calling V1Api->v1_instruments_prices_retrieve: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_instruments_prices_stream_retrieve**
> v1_instruments_prices_stream_retrieve()

Server-sent events with live cached prices for requested symbols.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_instruments_prices_stream_retrieve()
    except Exception as e:
        print("Exception when calling V1Api->v1_instruments_prices_stream_retrieve: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_instruments_quality_incidents_mute_create**
> v1_instruments_quality_incidents_mute_create(id)

Mute one quality incident for a number of minutes.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_instruments_quality_incidents_mute_create(id)
    except Exception as e:
        print("Exception when calling V1Api->v1_instruments_quality_incidents_mute_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_instruments_quality_incidents_resolve_create**
> v1_instruments_quality_incidents_resolve_create(id)

Close one quality incident as resolved.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_instruments_quality_incidents_resolve_create(id)
    except Exception as e:
        print("Exception when calling V1Api->v1_instruments_quality_incidents_resolve_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_instruments_quality_incidents_retrieve**
> v1_instruments_quality_incidents_retrieve()

List quality incidents. Use ``?status=open|muted|resolved|all``.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_instruments_quality_incidents_retrieve()
    except Exception as e:
        print("Exception when calling V1Api->v1_instruments_quality_incidents_retrieve: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_instruments_quality_retrieve**
> v1_instruments_quality_retrieve()

Return quality status for every active market and instrument.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_instruments_quality_retrieve()
    except Exception as e:
        print("Exception when calling V1Api->v1_instruments_quality_retrieve: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_instruments_quality_retrieve2**
> v1_instruments_quality_retrieve2(id)

Return a read-only quality summary for one instrument and timeframe.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_instruments_quality_retrieve2(id)
    except Exception as e:
        print("Exception when calling V1Api->v1_instruments_quality_retrieve2: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_instruments_retrieve**
> Instrument v1_instruments_retrieve(id)

Return one instrument by its UUID.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.models.instrument import Instrument
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_response = api_instance.v1_instruments_retrieve(id)
        print("The response of V1Api->v1_instruments_retrieve:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling V1Api->v1_instruments_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **id** | **UUID**|  | 

### Return type

[**Instrument**](Instrument.md)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** |  |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_public_reports_retrieve**
> v1_public_reports_retrieve(token)

Read-only public view for a share link. No login required.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    token = 'token_example' # str | 

    try:
        api_instance.v1_public_reports_retrieve(token)
    except Exception as e:
        print("Exception when calling V1Api->v1_public_reports_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **token** | **str**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_strategy_templates_retrieve**
> v1_strategy_templates_retrieve()

List the built-in strategy templates.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_strategy_templates_retrieve()
    except Exception as e:
        print("Exception when calling V1Api->v1_strategy_templates_retrieve: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_alerts_acknowledge_create**
> v1_workspaces_alerts_acknowledge_create(alert_id, workspace_id)

Acknowledge one open alert so escalation stops.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    alert_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_alerts_acknowledge_create(alert_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_alerts_acknowledge_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **alert_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_alerts_assign_create**
> v1_workspaces_alerts_assign_create(alert_id, workspace_id)

Assign an alert to a workspace member or clear the assignment.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    alert_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_alerts_assign_create(alert_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_alerts_assign_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **alert_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_alerts_inbox_retrieve**
> v1_workspaces_alerts_inbox_retrieve(workspace_id)

Return the caller's unread alert count and recent alerts with read state.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_alerts_inbox_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_alerts_inbox_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_alerts_read_all_create**
> v1_workspaces_alerts_read_all_create(workspace_id)

Mark all workspace alerts as read for the current user.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_alerts_read_all_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_alerts_read_all_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_alerts_read_create**
> v1_workspaces_alerts_read_create(alert_id, workspace_id)

Mark one alert as read for the current user.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    alert_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_alerts_read_create(alert_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_alerts_read_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **alert_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_alerts_resolve_create**
> v1_workspaces_alerts_resolve_create(alert_id, workspace_id)

Mark one workspace alert as resolved.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    alert_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_alerts_resolve_create(alert_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_alerts_resolve_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **alert_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_alerts_retrieve**
> v1_workspaces_alerts_retrieve(workspace_id)

List workspace alerts. Use ``?status=open|resolved|all|unread``.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_alerts_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_alerts_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_alerts_snooze_create**
> v1_workspaces_alerts_snooze_create(alert_id, workspace_id)

Snooze one open alert until a chosen time.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    alert_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_alerts_snooze_create(alert_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_alerts_snooze_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **alert_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_anomalies_retrieve**
> v1_workspaces_anomalies_retrieve(workspace_id)

Return detected anomalies for a workspace.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_anomalies_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_anomalies_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_api_tokens_create**
> v1_workspaces_api_tokens_create(workspace_id)

List active and revoked workspace API tokens and create a new one.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_api_tokens_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_api_tokens_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_api_tokens_partial_update**
> v1_workspaces_api_tokens_partial_update(token_id, workspace_id)

Set or clear the expiry time of one workspace API token.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    token_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_api_tokens_partial_update(token_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_api_tokens_partial_update: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **token_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_api_tokens_retrieve**
> v1_workspaces_api_tokens_retrieve(workspace_id)

List active and revoked workspace API tokens and create a new one.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_api_tokens_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_api_tokens_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_api_tokens_revoke_create**
> v1_workspaces_api_tokens_revoke_create(token_id, workspace_id)

Revoke one workspace API token.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    token_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_api_tokens_revoke_create(token_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_api_tokens_revoke_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **token_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_audit_export_retrieve**
> v1_workspaces_audit_export_retrieve(workspace_id)

Download workspace audit events as CSV (default) or JSON.

Use ``?format=json`` for newline-delimited JSON. Each row is one JSON
object, so large exports stream without loading the whole query.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_audit_export_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_audit_export_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_audit_retrieve**
> v1_workspaces_audit_retrieve(workspace_id)

List recent audit events for one workspace, newest first.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_audit_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_audit_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_candle_range_retrieve**
> v1_workspaces_backtests_candle_range_retrieve(workspace_id)

Report the stored candle coverage for one instrument and timeframe.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_candle_range_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_candle_range_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_compare_retrieve**
> v1_workspaces_backtests_compare_retrieve(workspace_id)

Compare two to five backtest runs side by side.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_compare_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_compare_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_create**
> v1_workspaces_backtests_create(workspace_id)

List backtest runs in a workspace and submit a new backtest.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_data_quality_retrieve**
> v1_workspaces_backtests_data_quality_retrieve(workspace_id)

Report candle coverage for one backtest input range.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_data_quality_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_data_quality_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_experiments_attach_create**
> v1_workspaces_backtests_experiments_attach_create(experiment_id, workspace_id)

Attach a completed backtest run to a pre-registered experiment.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    experiment_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_experiments_attach_create(experiment_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_experiments_attach_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **experiment_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_experiments_create**
> v1_workspaces_backtests_experiments_create(workspace_id)

List registered research experiments and register a completed run.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_experiments_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_experiments_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_experiments_export_retrieve**
> v1_workspaces_backtests_experiments_export_retrieve(experiment_id, workspace_id)

Download an archival JSON bundle or runs CSV for one experiment.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    experiment_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_experiments_export_retrieve(experiment_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_experiments_export_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **experiment_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_experiments_pre_register_create**
> v1_workspaces_backtests_experiments_pre_register_create(workspace_id)

Pin a planned single backtest as an experiment before it has run.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_experiments_pre_register_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_experiments_pre_register_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_experiments_retrieve**
> v1_workspaces_backtests_experiments_retrieve(workspace_id)

List registered research experiments and register a completed run.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_experiments_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_experiments_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_experiments_retrieve2**
> v1_workspaces_backtests_experiments_retrieve2(experiment_id, workspace_id)

One registered experiment with its definition, hashes and metrics.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    experiment_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_experiments_retrieve2(experiment_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_experiments_retrieve2: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **experiment_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_experiments_verifications_retrieve**
> v1_workspaces_backtests_experiments_verifications_retrieve(experiment_id, workspace_id)

Stored verification history of one experiment, newest first.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    experiment_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_experiments_verifications_retrieve(experiment_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_experiments_verifications_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **experiment_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_experiments_verify_create**
> v1_workspaces_backtests_experiments_verify_create(experiment_id, workspace_id)

Rerun an experiment's pinned backtest and report reproducibility.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    experiment_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_experiments_verify_create(experiment_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_experiments_verify_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **experiment_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_portfolio_create**
> v1_workspaces_backtests_portfolio_create(workspace_id)

List portfolio backtests and submit a new multi-leg backtest.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_portfolio_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_portfolio_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_portfolio_retrieve**
> v1_workspaces_backtests_portfolio_retrieve(workspace_id)

List portfolio backtests and submit a new multi-leg backtest.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_portfolio_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_portfolio_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_portfolio_retrieve2**
> v1_workspaces_backtests_portfolio_retrieve2(portfolio_id, workspace_id)

Return one portfolio backtest with legs and combined equity.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    portfolio_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_portfolio_retrieve2(portfolio_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_portfolio_retrieve2: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **portfolio_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_replay_retrieve**
> v1_workspaces_backtests_replay_retrieve(run_id, workspace_id)

Return a bar-by-bar replay of a backtest run.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    run_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_replay_retrieve(run_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_replay_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **run_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_retrieve**
> v1_workspaces_backtests_retrieve(workspace_id)

List backtest runs in a workspace and submit a new backtest.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_retrieve2**
> v1_workspaces_backtests_retrieve2(run_id, workspace_id)

Return one backtest run with its equity curve and trades.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    run_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_retrieve2(run_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_retrieve2: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **run_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_sweeps_create**
> v1_workspaces_backtests_sweeps_create(workspace_id)

List batch studies and create a parameter sweep or walk-forward study.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_sweeps_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_sweeps_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_sweeps_retrieve**
> v1_workspaces_backtests_sweeps_retrieve(workspace_id)

List batch studies and create a parameter sweep or walk-forward study.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_sweeps_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_sweeps_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_sweeps_retrieve2**
> v1_workspaces_backtests_sweeps_retrieve2(batch_id, workspace_id)

Return one batch study with its run summaries and ranking.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    batch_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_sweeps_retrieve2(batch_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_sweeps_retrieve2: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **batch_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_trades_csv_retrieve**
> v1_workspaces_backtests_trades_csv_retrieve(run_id, workspace_id)

Download the stored trades of one backtest run as CSV.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    run_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_trades_csv_retrieve(run_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_trades_csv_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **run_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_backtests_verify_create**
> v1_workspaces_backtests_verify_create(run_id, workspace_id)

Rerun a completed backtest from stored inputs and compare results.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    run_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_backtests_verify_create(run_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_backtests_verify_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **run_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_billing_create**
> v1_workspaces_billing_create(workspace_id)

Read billing state and start Stripe Checkout or the customer portal.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_billing_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_billing_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_billing_retrieve**
> v1_workspaces_billing_retrieve(workspace_id)

Read billing state and start Stripe Checkout or the customer portal.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_billing_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_billing_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_account_retrieve**
> v1_workspaces_brokers_account_retrieve(connection_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_account_retrieve(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_account_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_create**
> v1_workspaces_brokers_create(workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_disable_create**
> v1_workspaces_brokers_disable_create(connection_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_disable_create(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_disable_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_incidents_create**
> v1_workspaces_brokers_incidents_create(action, incident_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    action = 'action_example' # str | 
    incident_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_incidents_create(action, incident_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_incidents_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **action** | **str**|  | 
 **incident_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_incidents_retrieve**
> v1_workspaces_brokers_incidents_retrieve(workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_incidents_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_incidents_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_incidents_retrieve2**
> v1_workspaces_brokers_incidents_retrieve2(connection_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_incidents_retrieve2(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_incidents_retrieve2: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_kill_switch_create**
> v1_workspaces_brokers_kill_switch_create(workspace_id)

Read, pause or resume the workspace live broker kill switch.

Pausing live trading also cancels all open broker orders in the workspace.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_kill_switch_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_kill_switch_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_kill_switch_drill_retrieve**
> v1_workspaces_brokers_kill_switch_drill_retrieve(workspace_id)

Read-only drill report for the workspace kill switch.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_kill_switch_drill_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_kill_switch_drill_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_kill_switch_retrieve**
> v1_workspaces_brokers_kill_switch_retrieve(workspace_id)

Read, pause or resume the workspace live broker kill switch.

Pausing live trading also cancels all open broker orders in the workspace.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_kill_switch_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_kill_switch_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_live_approval_create**
> v1_workspaces_brokers_live_approval_create(action, connection_id, workspace_id)

Request, approve or reject live mode on one connection.

The requester and the approver must be different workspace members.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    action = 'action_example' # str | 
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_live_approval_create(action, connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_live_approval_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **action** | **str**|  | 
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_orders_cancel_create**
> v1_workspaces_brokers_orders_cancel_create(connection_id, order_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    order_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_orders_cancel_create(connection_id, order_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_orders_cancel_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **order_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_orders_create**
> v1_workspaces_brokers_orders_create(connection_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_orders_create(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_orders_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_orders_retrieve**
> v1_workspaces_brokers_orders_retrieve(connection_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_orders_retrieve(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_orders_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_orders_sync_create**
> v1_workspaces_brokers_orders_sync_create(connection_id, workspace_id)

Refresh open broker orders from the provider and store fills.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_orders_sync_create(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_orders_sync_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_partial_update**
> v1_workspaces_brokers_partial_update(connection_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_partial_update(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_partial_update: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_promotion_checklist_retrieve**
> v1_workspaces_brokers_promotion_checklist_retrieve(connection_id, workspace_id)

Readiness checklist for promoting a broker connection to live.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_promotion_checklist_retrieve(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_promotion_checklist_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_reconciliation_create**
> v1_workspaces_brokers_reconciliation_create(connection_id, workspace_id)

Run and list reconciliation reports for one connection.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_reconciliation_create(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_reconciliation_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_reconciliation_retrieve**
> v1_workspaces_brokers_reconciliation_retrieve(connection_id, workspace_id)

Run and list reconciliation reports for one connection.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_reconciliation_retrieve(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_reconciliation_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_retrieve**
> v1_workspaces_brokers_retrieve(workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_retrieve2**
> v1_workspaces_brokers_retrieve2(connection_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_retrieve2(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_retrieve2: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_strategies_create**
> v1_workspaces_brokers_strategies_create(connection_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_strategies_create(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_strategies_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_strategies_destroy**
> v1_workspaces_brokers_strategies_destroy(connection_id, link_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    link_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_strategies_destroy(connection_id, link_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_strategies_destroy: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **link_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**204** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_strategies_partial_update**
> v1_workspaces_brokers_strategies_partial_update(connection_id, link_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    link_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_strategies_partial_update(connection_id, link_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_strategies_partial_update: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **link_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_strategies_retrieve**
> v1_workspaces_brokers_strategies_retrieve(connection_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_strategies_retrieve(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_strategies_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_strategy_links_performance_retrieve**
> v1_workspaces_brokers_strategy_links_performance_retrieve(link_id, workspace_id)

Aggregated performance for one broker strategy link.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    link_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_strategy_links_performance_retrieve(link_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_strategy_links_performance_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **link_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_strategy_links_readiness_retrieve**
> v1_workspaces_brokers_strategy_links_readiness_retrieve(link_id, workspace_id)

Readiness checklist for one broker strategy link.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    link_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_strategy_links_readiness_retrieve(link_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_strategy_links_readiness_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **link_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_stream_retrieve**
> v1_workspaces_brokers_stream_retrieve(connection_id, workspace_id)

Server-sent events with live positions, account and orders.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_stream_retrieve(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_stream_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_brokers_verify_create**
> v1_workspaces_brokers_verify_create(connection_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    connection_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_brokers_verify_create(connection_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_brokers_verify_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **connection_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_comments_create**
> v1_workspaces_comments_create(workspace_id)

List and add short comments on a strategy version or backtest run.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_comments_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_comments_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_comments_destroy**
> v1_workspaces_comments_destroy(comment_id, workspace_id)

Delete one comment. Only the author or a workspace owner/admin may.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    comment_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_comments_destroy(comment_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_comments_destroy: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **comment_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**204** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_comments_retrieve**
> v1_workspaces_comments_retrieve(workspace_id)

List and add short comments on a strategy version or backtest run.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_comments_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_comments_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_create**
> v1_workspaces_create()

List the caller's workspaces and create a new workspace.

The list shows only workspaces where the caller has a membership. The
owner of a new workspace is always the caller.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_workspaces_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_invitations_accept_create**
> v1_workspaces_invitations_accept_create()

Accept an invitation as the signed-in invited user.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_workspaces_invitations_accept_create()
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_invitations_accept_create: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_invitations_create**
> v1_workspaces_invitations_create(workspace_id)

List pending invitations or invite a new member by email.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_invitations_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_invitations_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_invitations_destroy**
> v1_workspaces_invitations_destroy(invitation_id, workspace_id)

Revoke a pending workspace invitation.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    invitation_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_invitations_destroy(invitation_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_invitations_destroy: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **invitation_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**204** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_invitations_lookup_retrieve**
> v1_workspaces_invitations_lookup_retrieve()

Public lookup of an invitation by its email token.

### Example


```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)


# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_workspaces_invitations_lookup_retrieve()
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_invitations_lookup_retrieve: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

No authorization required

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_invitations_retrieve**
> v1_workspaces_invitations_retrieve(workspace_id)

List pending invitations or invite a new member by email.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_invitations_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_invitations_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_members_destroy**
> v1_workspaces_members_destroy(membership_id, workspace_id)

Change a member role or remove a member.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    membership_id = 56 # int | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_members_destroy(membership_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_members_destroy: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **membership_id** | **int**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**204** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_members_partial_update**
> v1_workspaces_members_partial_update(membership_id, workspace_id)

Change a member role or remove a member.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    membership_id = 56 # int | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_members_partial_update(membership_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_members_partial_update: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **membership_id** | **int**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_members_retrieve**
> v1_workspaces_members_retrieve(workspace_id)

List members of one workspace.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_members_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_members_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_notifications_deliveries_retrieve**
> v1_workspaces_notifications_deliveries_retrieve(workspace_id)

List alert delivery attempts. Use ``?status=attention|failed|...|all``.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_notifications_deliveries_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_notifications_deliveries_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_notifications_partial_update**
> v1_workspaces_notifications_partial_update(workspace_id)

Read or update alert email and webhook delivery settings.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_notifications_partial_update(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_notifications_partial_update: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_notifications_retrieve**
> v1_workspaces_notifications_retrieve(workspace_id)

Read or update alert email and webhook delivery settings.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_notifications_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_notifications_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_notifications_test_create**
> v1_workspaces_notifications_test_create(workspace_id)

Send a test alert through every enabled alert channel.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_notifications_test_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_notifications_test_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_archive_create**
> v1_workspaces_paper_accounts_archive_create(account_id, workspace_id)

Archive or restore a paper account.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_archive_create(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_archive_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_cash_adjustment_create**
> v1_workspaces_paper_accounts_cash_adjustment_create(account_id, workspace_id)

Add or remove cash with a required reason.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_cash_adjustment_create(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_cash_adjustment_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_clone_create**
> v1_workspaces_paper_accounts_clone_create(account_id, workspace_id)

Clone account settings into a new empty account.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_clone_create(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_clone_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_control_create**
> v1_workspaces_paper_accounts_control_create(account_id, workspace_id)

Read or set the kill switch and safety pause for one paper account.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_control_create(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_control_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_control_retrieve**
> v1_workspaces_paper_accounts_control_retrieve(account_id, workspace_id)

Read or set the kill switch and safety pause for one paper account.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_control_retrieve(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_control_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_create**
> v1_workspaces_paper_accounts_create(workspace_id)

List paper accounts with their summary and create a new account.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_equity_history_retrieve**
> v1_workspaces_paper_accounts_equity_history_retrieve(account_id, workspace_id)

Return daily equity snapshots for one paper account, oldest first.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_equity_history_retrieve(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_equity_history_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_ledger_retrieve**
> v1_workspaces_paper_accounts_ledger_retrieve(account_id, workspace_id)

List the append-only cash ledger entries for one paper account.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_ledger_retrieve(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_ledger_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_orders_cancel_create**
> v1_workspaces_paper_accounts_orders_cancel_create(account_id, order_id, workspace_id)

Cancel an open paper order.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    order_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_orders_cancel_create(account_id, order_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_orders_cancel_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **order_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_orders_create**
> v1_workspaces_paper_accounts_orders_create(account_id, workspace_id)

List a paper account's orders and place a new order.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_orders_create(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_orders_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_orders_retrieve**
> v1_workspaces_paper_accounts_orders_retrieve(account_id, workspace_id)

List a paper account's orders and place a new order.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_orders_retrieve(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_orders_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_orders_retrieve2**
> v1_workspaces_paper_accounts_orders_retrieve2(account_id, order_id, workspace_id)

Return one paper order with its fills and lifecycle events.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    order_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_orders_retrieve2(account_id, order_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_orders_retrieve2: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **order_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_partial_update**
> v1_workspaces_paper_accounts_partial_update(account_id, workspace_id)

Return one paper account with cash, positions and equity.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_partial_update(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_partial_update: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_reconciliation_retrieve**
> v1_workspaces_paper_accounts_reconciliation_retrieve(account_id, workspace_id)

Compare stored paper cash, orders, fills and the cash ledger.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_reconciliation_retrieve(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_reconciliation_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_reset_create**
> v1_workspaces_paper_accounts_reset_create(account_id, workspace_id)

Clear account trading history and restore starting cash.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_reset_create(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_reset_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_retrieve**
> v1_workspaces_paper_accounts_retrieve(workspace_id)

List paper accounts with their summary and create a new account.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_retrieve2**
> v1_workspaces_paper_accounts_retrieve2(account_id, workspace_id)

Return one paper account with cash, positions and equity.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_retrieve2(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_retrieve2: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_risk_retrieve**
> v1_workspaces_paper_accounts_risk_retrieve(account_id, workspace_id)

Return a VaR and price-shock stress summary for one paper account.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_risk_retrieve(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_risk_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_strategies_create**
> v1_workspaces_paper_accounts_strategies_create(account_id, workspace_id)

List strategy links for an account and link a new version.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_strategies_create(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_strategies_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_strategies_destroy**
> v1_workspaces_paper_accounts_strategies_destroy(account_id, link_id, workspace_id)

Read, update or delete one strategy link of a paper account.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    link_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_strategies_destroy(account_id, link_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_strategies_destroy: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **link_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**204** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_strategies_partial_update**
> v1_workspaces_paper_accounts_strategies_partial_update(account_id, link_id, workspace_id)

Read, update or delete one strategy link of a paper account.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    link_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_strategies_partial_update(account_id, link_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_strategies_partial_update: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **link_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_strategies_performance_retrieve**
> v1_workspaces_paper_accounts_strategies_performance_retrieve(account_id, link_id, workspace_id)

Return paper performance and a matching-backtest comparison for one link.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    link_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_strategies_performance_retrieve(account_id, link_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_strategies_performance_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **link_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_strategies_retrieve**
> v1_workspaces_paper_accounts_strategies_retrieve(account_id, workspace_id)

List strategy links for an account and link a new version.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_strategies_retrieve(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_strategies_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_strategies_retrieve2**
> v1_workspaces_paper_accounts_strategies_retrieve2(account_id, link_id, workspace_id)

Read, update or delete one strategy link of a paper account.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    link_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_strategies_retrieve2(account_id, link_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_strategies_retrieve2: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **link_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_stream_retrieve**
> v1_workspaces_paper_accounts_stream_retrieve(account_id, workspace_id)

Server-sent events with live equity and intraday P&L for one account.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_stream_retrieve(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_stream_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_tax_lots_export_retrieve**
> v1_workspaces_paper_accounts_tax_lots_export_retrieve(account_id, workspace_id)

Download FIFO tax lots and realized gains as CSV.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_tax_lots_export_retrieve(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_tax_lots_export_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_accounts_tax_lots_retrieve**
> v1_workspaces_paper_accounts_tax_lots_retrieve(account_id, workspace_id)

Return FIFO tax lots and realized gains for one paper account.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    account_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_accounts_tax_lots_retrieve(account_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_accounts_tax_lots_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **account_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_attribution_retrieve**
> v1_workspaces_paper_attribution_retrieve(workspace_id)

Aggregate paper performance by strategy and instrument for a workspace.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_attribution_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_attribution_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_bulk_control_create**
> v1_workspaces_paper_bulk_control_create(workspace_id)

Pause or resume many paper accounts or strategy links.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_bulk_control_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_bulk_control_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_control_create**
> v1_workspaces_paper_control_create(workspace_id)

Read or set the workspace kill switch for automatic paper trading.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_control_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_control_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_control_retrieve**
> v1_workspaces_paper_control_retrieve(workspace_id)

Read or set the workspace kill switch for automatic paper trading.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_control_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_control_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_execution_anomalies_retrieve**
> v1_workspaces_paper_execution_anomalies_retrieve(workspace_id)

List recorded paper execution anomalies for the workspace.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_execution_anomalies_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_execution_anomalies_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_incidents_retrieve**
> v1_workspaces_paper_incidents_retrieve(workspace_id)

Return alerts and audit events for paper account incidents.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_incidents_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_incidents_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_operations_status_retrieve**
> v1_workspaces_paper_operations_status_retrieve(workspace_id)

Return read-only health of autonomous paper operation for the workspace.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_operations_status_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_operations_status_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_portfolio_optimize_create**
> v1_workspaces_paper_portfolio_optimize_create(workspace_id)

Compute mean-variance target weights and rebalance order deltas.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_portfolio_optimize_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_portfolio_optimize_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_portfolio_partial_update**
> v1_workspaces_paper_portfolio_partial_update(workspace_id)

Read or update workspace portfolio limits and current exposures.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_portfolio_partial_update(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_portfolio_partial_update: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_portfolio_retrieve**
> v1_workspaces_paper_portfolio_retrieve(workspace_id)

Read or update workspace portfolio limits and current exposures.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_portfolio_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_portfolio_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_portfolio_risk_retrieve**
> v1_workspaces_paper_portfolio_risk_retrieve(workspace_id)

Aggregate VaR and stress results across a workspace's paper accounts.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_portfolio_risk_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_portfolio_risk_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_portfolio_simulate_create**
> v1_workspaces_paper_portfolio_simulate_create(workspace_id)

Simulate a portfolio rebalance and report limit breaches without trading.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_portfolio_simulate_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_portfolio_simulate_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_paper_risk_decisions_retrieve**
> v1_workspaces_paper_risk_decisions_retrieve(workspace_id)

List recorded paper risk-limit decisions for the workspace.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_paper_risk_decisions_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_paper_risk_decisions_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_reports_create**
> v1_workspaces_reports_create(workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_reports_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_reports_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_reports_destroy**
> v1_workspaces_reports_destroy(report_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    report_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_reports_destroy(report_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_reports_destroy: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **report_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**204** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_reports_export_retrieve**
> v1_workspaces_reports_export_retrieve(section, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    section = 'section_example' # str | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_reports_export_retrieve(section, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_reports_export_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **section** | **str**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_reports_partial_update**
> v1_workspaces_reports_partial_update(report_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    report_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_reports_partial_update(report_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_reports_partial_update: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **report_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_reports_retrieve**
> v1_workspaces_reports_retrieve(workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_reports_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_reports_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_reports_retrieve2**
> v1_workspaces_reports_retrieve2(report_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    report_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_reports_retrieve2(report_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_reports_retrieve2: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **report_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_reports_run_create**
> v1_workspaces_reports_run_create(report_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    report_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_reports_run_create(report_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_reports_run_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **report_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_retrieve**
> v1_workspaces_retrieve()

List the caller's workspaces and create a new workspace.

The list shows only workspaces where the caller has a membership. The
owner of a new workspace is always the caller.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)

    try:
        api_instance.v1_workspaces_retrieve()
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_retrieve: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_roles_retrieve**
> v1_workspaces_roles_retrieve(workspace_id)

Return the caller's role and the capabilities of each workspace role.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_roles_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_roles_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_runner_health_retrieve**
> v1_workspaces_runner_health_retrieve(workspace_id)

Return sandbox runner mode, reachability and recent run counts.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_runner_health_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_runner_health_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_scheduled_jobs_acknowledge_create**
> v1_workspaces_scheduled_jobs_acknowledge_create(job_name, workspace_id)

Clear dead-letter state for a scheduled job so it can run again.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    job_name = 'job_name_example' # str | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_scheduled_jobs_acknowledge_create(job_name, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_scheduled_jobs_acknowledge_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **job_name** | **str**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_secrets_rotate_create**
> v1_workspaces_secrets_rotate_create(workspace_id)

Check and rotate workspace secrets in one call.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_secrets_rotate_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_secrets_rotate_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_secrets_rotate_retrieve**
> v1_workspaces_secrets_rotate_retrieve(workspace_id)

Check and rotate workspace secrets in one call.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_secrets_rotate_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_secrets_rotate_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_share_links_create**
> v1_workspaces_share_links_create(workspace_id)

List active share links and create a new read-only link.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_share_links_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_share_links_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_share_links_destroy**
> v1_workspaces_share_links_destroy(link_id, workspace_id)

Revoke one share link.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    link_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_share_links_destroy(link_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_share_links_destroy: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **link_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**204** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_share_links_retrieve**
> v1_workspaces_share_links_retrieve(workspace_id)

List active share links and create a new read-only link.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_share_links_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_share_links_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_sso_partial_update**
> v1_workspaces_sso_partial_update(workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_sso_partial_update(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_sso_partial_update: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_sso_retrieve**
> v1_workspaces_sso_retrieve(workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_sso_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_sso_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_check_code_create**
> v1_workspaces_strategies_check_code_create(workspace_id)

Check strategy code syntax and blocked imports without saving or running.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_check_code_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_check_code_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_create**
> v1_workspaces_strategies_create(workspace_id)

List strategies in a workspace and create a new one.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_from_template_create**
> v1_workspaces_strategies_from_template_create(workspace_id)

Create a strategy in a workspace from a built-in template.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_from_template_create(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_from_template_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_retrieve**
> v1_workspaces_strategies_retrieve(workspace_id)

List strategies in a workspace and create a new one.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_retrieve2**
> v1_workspaces_strategies_retrieve2(strategy_id, workspace_id)

Return one strategy from the workspace.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_retrieve2(strategy_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_retrieve2: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_share_create**
> v1_workspaces_strategies_share_create(strategy_id, workspace_id)

Share (clone) a strategy from this workspace into another workspace.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_share_create(strategy_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_share_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_create**
> v1_workspaces_strategies_versions_create(strategy_id, workspace_id)

List a strategy's versions (newest first) and add a new version.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_create(strategy_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_diff_retrieve**
> v1_workspaces_strategies_versions_diff_retrieve(strategy_id, version_id, workspace_id)

Return a unified diff between one version and a comparison version.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    version_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_diff_retrieve(strategy_id, version_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_diff_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **version_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_live_approval_approve_create**
> v1_workspaces_strategies_versions_live_approval_approve_create(strategy_id, version_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    version_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_live_approval_approve_create(strategy_id, version_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_live_approval_approve_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **version_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_live_approval_reject_create**
> v1_workspaces_strategies_versions_live_approval_reject_create(strategy_id, version_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    version_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_live_approval_reject_create(strategy_id, version_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_live_approval_reject_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **version_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_live_approval_request_create**
> v1_workspaces_strategies_versions_live_approval_request_create(strategy_id, version_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    version_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_live_approval_request_create(strategy_id, version_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_live_approval_request_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **version_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_live_approval_stream_retrieve**
> v1_workspaces_strategies_versions_live_approval_stream_retrieve(strategy_id, version_id, workspace_id)

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    version_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_live_approval_stream_retrieve(strategy_id, version_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_live_approval_stream_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **version_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_parameters_retrieve**
> v1_workspaces_strategies_versions_parameters_retrieve(strategy_id, version_id, workspace_id)

Return typed parameter names and defaults for one strategy version.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    version_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_parameters_retrieve(strategy_id, version_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_parameters_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **version_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_retrieve**
> v1_workspaces_strategies_versions_retrieve(strategy_id, workspace_id)

List a strategy's versions (newest first) and add a new version.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_retrieve(strategy_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_retrieve2**
> v1_workspaces_strategies_versions_retrieve2(strategy_id, version_id, workspace_id)

Return one immutable strategy version.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    version_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_retrieve2(strategy_id, version_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_retrieve2: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **version_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_rollback_create**
> v1_workspaces_strategies_versions_rollback_create(strategy_id, version_id, workspace_id)

Create a new version that restores an older version's code and params.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    version_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_rollback_create(strategy_id, version_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_rollback_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **version_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_rollback_retrieve**
> v1_workspaces_strategies_versions_rollback_retrieve(strategy_id, version_id, workspace_id)

Create a new version that restores an older version's code and params.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    version_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_rollback_retrieve(strategy_id, version_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_rollback_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **version_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_run_create**
> v1_workspaces_strategies_versions_run_create(strategy_id, version_id, workspace_id)

Run one strategy version through the runner and return its signals.

Owners, admins and members can run. A viewer gets 403. Invalid input is
a 400; sandbox and output failures are a 502 with a generic message.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    version_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_run_create(strategy_id, version_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_run_create: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **version_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_runs_retrieve**
> v1_workspaces_strategies_versions_runs_retrieve(strategy_id, version_id, workspace_id)

List recent sandbox runs recorded for one strategy version.

Any member of the workspace, viewers included, can read run history.
The list is newest first and holds at most 100 runs.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    version_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_runs_retrieve(strategy_id, version_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_runs_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **version_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_state_destroy**
> v1_workspaces_strategies_versions_state_destroy(strategy_id, version_id, workspace_id)

Read or reset the state one strategy version saved across runs.

Any workspace member, viewers included, can read the state. Reset needs a
write role, clears the state in a new revision and is audited.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    version_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_state_destroy(strategy_id, version_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_state_destroy: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **version_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**204** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_strategies_versions_state_retrieve**
> v1_workspaces_strategies_versions_state_retrieve(strategy_id, version_id, workspace_id)

Read or reset the state one strategy version saved across runs.

Any workspace member, viewers included, can read the state. Reset needs a
write role, clears the state in a new revision and is audited.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    strategy_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    version_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_strategies_versions_state_retrieve(strategy_id, version_id, workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_strategies_versions_state_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **strategy_id** | **UUID**|  | 
 **version_id** | **UUID**|  | 
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_system_health_retrieve**
> v1_workspaces_system_health_retrieve(workspace_id)

Return background service heartbeats, job ledger and queue backlog health.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_system_health_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_system_health_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_usage_partial_update**
> v1_workspaces_usage_partial_update(workspace_id)

Read or update workspace usage counters and quotas.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_usage_partial_update(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_usage_partial_update: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **v1_workspaces_usage_retrieve**
> v1_workspaces_usage_retrieve(workspace_id)

Read or update workspace usage counters and quotas.

### Example

* Api Key Authentication (cookieAuth):

```python
import aegis_generated
from aegis_generated.rest import ApiException
from pprint import pprint

# Defining the host is optional and defaults to http://localhost
# See configuration.py for a list of all supported configuration parameters.
configuration = aegis_generated.Configuration(
    host = "http://localhost"
)

# The client must configure the authentication and authorization parameters
# in accordance with the API server security policy.
# Examples for each auth method are provided below, use the example that
# satisfies your auth use case.

# Configure API key authorization: cookieAuth
configuration.api_key['cookieAuth'] = os.environ["API_KEY"]

# Uncomment below to setup prefix (e.g. Bearer) for API key, if needed
# configuration.api_key_prefix['cookieAuth'] = 'Bearer'

# Enter a context with an instance of the API client
with aegis_generated.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = aegis_generated.V1Api(api_client)
    workspace_id = UUID('38400000-8cf0-11bd-b23e-10b96e4ef00d') # UUID | 

    try:
        api_instance.v1_workspaces_usage_retrieve(workspace_id)
    except Exception as e:
        print("Exception when calling V1Api->v1_workspaces_usage_retrieve: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **workspace_id** | **UUID**|  | 

### Return type

void (empty response body)

### Authorization

[cookieAuth](../README.md#cookieAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: Not defined

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | No response body |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

