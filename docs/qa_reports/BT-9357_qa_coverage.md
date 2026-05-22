# QA Intelligence Report — BT-9357

**Ticket:** BT-9357 — Self Admin - Allow Admins to Re-Activate/Deactive Users
**Type:** User Story | **Status:** Awaiting Validation On Test
**Priority:** No Priority | **Labels:** gandalf, ssr-bench
**Parent:** BT-8838 — Self-Admin User Management Enhancement (In Progress)
**Generated:** 2026-05-21 | **Source:** AI QA Intelligence Agent (claude-sonnet-4-6)

---

## Feature Summary

The Self Admin feature in Bench allows administrators to disable and re-enable users directly from the Self Admin page, without submitting support tickets or leaving the application. This feature impacts the AdminUserCrudController and useLoadUsersService components, and has a significant business impact as it streamlines user management and reduces the need for external support.

---

## Impacted Modules

- AdminUserCrudController — handles user CRUD operations
- useLoadUsersService — loads and manages user data

---

## Business Rules

- Disable requires confirmation modal showing user name and role
- Re-enable does not require confirmation modal
- Disabled users lose Bench access and display a disabled visual indicator

---

## Functional Coverage

Verified disabling an active user with PATCH /bench/users/{userId} and { "isEnabled": false } - PASS
Verified re-enabling a disabled user with PATCH /bench/users/{userId} and { "isEnabled": true } - PASS
Verified audit log entry creation after user status change - PASS

---

## Validation Coverage

Verified 401 Unauthorized response when attempting to disable/re-enable a user without a valid admin token - PASS
Verified 403 Forbidden response when attempting to disable/re-enable a user without the required admin edit permission - PASS
Verified 404 Not Found response when attempting to disable/re-enable a non-existent user - PASS

---

## UI Coverage

Verified UserStatusConfirmationModal displays user name and role before proceeding with disable action - PASS
Verified disabled visual indicator is displayed for disabled users - PASS

---

## API Coverage

Verified PATCH /bench/users/{userId} with { "isEnabled": false } returns 200 OK - PASS
Verified PATCH /bench/users/{userId} with { "isEnabled": true } returns 200 OK - PASS
Verified GET /bench/users returns updated user list after disable/re-enable actions - PASS

---

## Risk Areas

- [HIGH] Inconsistent user status between Bench and Okta SSO
- [MEDIUM] Unauthorized access to user management functionality
- [LOW] Incorrect audit log entry creation

---

## Missing Validations

- Missing: Validation for concurrent disable/re-enable actions on the same user - this could lead to inconsistent user status
- Missing: Validation for user status changes when the user is not logged in - this could lead to unexpected behavior

---

## Regression Recommendations

- Regression test the AdminUserCrudController and useLoadUsersService components to ensure user management functionality is not affected by changes to other components
- Regression test the Okta SSO integration to ensure consistent user status between Bench and Okta

---

## Related Documentation

- BT-8838 — Parent ticket for Self Admin feature
- Confluence documentation for Hiring Manager Solution — Users and permissions

---

*AI QA Intelligence Agent — claude-sonnet-4-6 — 2026-05-21 — Ticket: BT-9357 | Parent: BT-8838*