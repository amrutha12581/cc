# Database ER Diagram

```mermaid
erDiagram
    DEPARTMENTS {
        int id PK
        string name
        string code UK
    }
    USERS {
        int id PK
        text login_id UK
        string name
        text password_hash
        enum role
        int department_id FK "Null only for Principal"
        boolean is_active
        boolean must_change_password
        int failed_attempts
        datetime locked_until
        datetime created_at
    }
    STUDENT_PROFILES {
        int user_id PK, FK
        text usn UK
        int current_proctor_id FK "Nullable"
    }
    STAFF_PROFILES {
        int user_id PK, FK
        text pno UK
    }
    PROCTOR_ASSIGNMENTS {
        int id PK
        int proctor_id FK
        int student_id FK
        datetime start_date
        datetime end_date
        boolean is_active
    }
    COMPLAINTS {
        int id PK
        string complaint_code UK
        int complainant_id FK
        enum complainant_role
        string title
        text description
        enum selected_category
        enum ai_category "Nullable"
        boolean mismatch_flag
        int target_student_id FK "Nullable"
        int department_id FK
        int assigned_authority_id FK
        enum status
        string seriousness
        enum ai_status
        enum ai_priority
        enum initial_priority
        enum current_priority
        float priority_score
        int priority_overridden_by FK "Nullable"
        datetime last_assessed_at "Nullable"
        datetime withdrawn_at "Nullable"
        text withdrawn_reason "Nullable"
        int version
        datetime created_at
        datetime updated_at
        datetime resolved_at "Nullable"
    }
    COMPLAINT_REVISIONS {
        int id PK
        int complaint_id FK
        int edited_by FK
        string old_title
        text old_description
        enum old_category
        json changes_json
        datetime edited_at
    }
    ATTACHMENTS {
        int id PK
        int complaint_id FK
        string file_name
        string file_type
        text storage_ref UK
        datetime uploaded_at
    }
    MESSAGES {
        int id PK
        int complaint_id FK
        int sender_id FK
        int receiver_id FK
        text content
        datetime created_at
        datetime read_at
    }
    STATUS_HISTORY {
        int id PK
        int complaint_id FK
        int changed_by FK
        enum previous_status "Nullable"
        enum new_status
        text note
        datetime created_at
    }
    ESCALATIONS {
        int id PK
        int complaint_id FK
        int previous_authority_id FK
        int new_authority_id FK
        text reason
        datetime created_at
    }
    NOTIFICATIONS {
        int id PK
        int user_id FK
        int complaint_id FK
        string notification_type
        text message
        datetime created_at
        datetime read_at
    }
    PRIORITY_HISTORY {
        int id PK
        int complaint_id FK
        enum previous_priority
        enum new_priority
        float priority_score
        int assessed_by FK
        datetime created_at
    }
    AUDIT_LOG {
        int id PK
        int actor_user_id FK
        string action
        string entity_type
        string entity_id
        json details_json
        datetime created_at
    }

    DEPARTMENTS ||--o{ USERS : has
    USERS ||--o| STUDENT_PROFILES : student_identity
    USERS ||--o| STAFF_PROFILES : staff_identity
    USERS ||--o{ PROCTOR_ASSIGNMENTS : proctor
    USERS ||--o{ PROCTOR_ASSIGNMENTS : assigned_student
    USERS o|--o{ STUDENT_PROFILES : current_proctor
    USERS ||--o{ COMPLAINTS : submits
    USERS ||--o{ COMPLAINTS : assigned_authority
    USERS ||--o{ COMPLAINTS : target_student
    USERS ||--o{ COMPLAINTS : priority_override
    DEPARTMENTS ||--o{ COMPLAINTS : categorizes
    COMPLAINTS ||--o{ COMPLAINT_REVISIONS : revised_as
    USERS ||--o{ COMPLAINT_REVISIONS : edits
    COMPLAINTS ||--o{ ATTACHMENTS : includes
    COMPLAINTS ||--o{ MESSAGES : contains
    USERS ||--o{ MESSAGES : sends
    USERS ||--o{ MESSAGES : receives
    COMPLAINTS ||--o{ STATUS_HISTORY : records
    USERS ||--o{ STATUS_HISTORY : changes
    COMPLAINTS ||--o{ ESCALATIONS : escalated
    USERS ||--o{ ESCALATIONS : prior_authority
    USERS ||--o{ ESCALATIONS : new_authority
    USERS ||--o{ NOTIFICATIONS : receives
    COMPLAINTS o|--o{ NOTIFICATIONS : relates_to
    COMPLAINTS ||--o{ PRIORITY_HISTORY : assessed
    USERS o|--o{ PRIORITY_HISTORY : assessed_by
    USERS o|--o{ AUDIT_LOG : acts
```

Database partial unique indexes enforce one active HOD per department, one Principal account, and at most one active Proctor assignment per student. The users table also enforces the Principal department exception and uppercase unique login IDs.

Timestamp columns are timezone-aware and normalized to UTC by the application model type.
