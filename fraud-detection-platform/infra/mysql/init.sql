-- fraud_detection database schema
-- Engine: InnoDB, charset: utf8mb4
-- UUIDs: CHAR(36), money: DECIMAL, flexible data: JSON

CREATE DATABASE IF NOT EXISTS fraud_detection
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE fraud_detection;

-- ─────────────────────────────────────────────────────────────────────────────
-- merchants
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE merchants (
    id            CHAR(36)     NOT NULL DEFAULT (UUID()),
    name          VARCHAR(255) NOT NULL,
    email         VARCHAR(255) NOT NULL,
    status        ENUM('active','suspended','pending') NOT NULL DEFAULT 'pending',
    webhook_url   VARCHAR(512),
    settings      JSON,
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_merchant_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─────────────────────────────────────────────────────────────────────────────
-- users  (analysts, admins, ml_engineers; merchants use api_keys)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE users (
    id            CHAR(36)     NOT NULL DEFAULT (UUID()),
    email         VARCHAR(255) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    full_name     VARCHAR(255) NOT NULL,
    role          ENUM('merchant','analyst','admin','ml_engineer') NOT NULL,
    merchant_id   CHAR(36),
    is_active     TINYINT(1)   NOT NULL DEFAULT 1,
    last_login_at DATETIME,
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_user_email (email),
    CONSTRAINT fk_user_merchant FOREIGN KEY (merchant_id) REFERENCES merchants(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─────────────────────────────────────────────────────────────────────────────
-- api_keys  (merchant authentication; only SHA-256 hash stored)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE api_keys (
    id            CHAR(36)     NOT NULL DEFAULT (UUID()),
    merchant_id   CHAR(36)     NOT NULL,
    key_prefix    VARCHAR(12)  NOT NULL,          -- first 8 chars shown in UI
    key_hash      CHAR(64)     NOT NULL,           -- SHA-256 hex
    name          VARCHAR(255) NOT NULL,
    is_active     TINYINT(1)   NOT NULL DEFAULT 1,
    last_used_at  DATETIME,
    expires_at    DATETIME,
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_key_hash (key_hash),
    CONSTRAINT fk_apikey_merchant FOREIGN KEY (merchant_id) REFERENCES merchants(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─────────────────────────────────────────────────────────────────────────────
-- refresh_tokens
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE refresh_tokens (
    id            CHAR(36)     NOT NULL DEFAULT (UUID()),
    user_id       CHAR(36)     NOT NULL,
    token_hash    CHAR(64)     NOT NULL,
    expires_at    DATETIME     NOT NULL,
    revoked       TINYINT(1)   NOT NULL DEFAULT 0,
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_token_hash (token_hash),
    CONSTRAINT fk_rt_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─────────────────────────────────────────────────────────────────────────────
-- transactions
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE transactions (
    id                CHAR(36)       NOT NULL DEFAULT (UUID()),
    merchant_id       CHAR(36)       NOT NULL,
    idempotency_key   VARCHAR(128)   NOT NULL,
    user_ref          VARCHAR(255)   NOT NULL,   -- external user/card identifier
    amount            DECIMAL(18,4)  NOT NULL,
    currency          CHAR(3)        NOT NULL DEFAULT 'USD',
    country           CHAR(2)        NOT NULL,
    payment_method    ENUM('card','bank_transfer','wallet','crypto') NOT NULL,
    card_bin          CHAR(6),
    card_last4        CHAR(4),
    card_country      CHAR(2),
    ip_address        VARCHAR(45),
    device_id         VARCHAR(255),
    metadata          JSON,
    status            ENUM('pending','approved','review','blocked') NOT NULL DEFAULT 'pending',
    created_at        DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at        DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_idempotency (merchant_id, idempotency_key),
    KEY idx_user_ref (user_ref),
    KEY idx_merchant_created (merchant_id, created_at),
    KEY idx_status (status),
    CONSTRAINT fk_txn_merchant FOREIGN KEY (merchant_id) REFERENCES merchants(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─────────────────────────────────────────────────────────────────────────────
-- fraud_decisions  (one per transaction, written by scoring service)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE fraud_decisions (
    id              CHAR(36)      NOT NULL DEFAULT (UUID()),
    transaction_id  CHAR(36)      NOT NULL,
    fraud_score     DECIMAL(6,4)  NOT NULL,   -- 0.0000 – 1.0000
    decision        ENUM('approve','review','block') NOT NULL,
    model_version   VARCHAR(64),
    rules_triggered JSON,                      -- array of rule names
    reasons         JSON,                      -- SHAP top-5 feature contributions
    used_fallback   TINYINT(1)    NOT NULL DEFAULT 0,
    latency_ms      DECIMAL(8,2),
    created_at      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_fd_transaction (transaction_id),
    CONSTRAINT fk_fd_transaction FOREIGN KEY (transaction_id) REFERENCES transactions(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─────────────────────────────────────────────────────────────────────────────
-- review_cases  (transactions routed to analyst queue)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE review_cases (
    id              CHAR(36)     NOT NULL DEFAULT (UUID()),
    transaction_id  CHAR(36)     NOT NULL,
    assigned_to     CHAR(36),                  -- analyst user_id
    status          ENUM('open','in_progress','resolved') NOT NULL DEFAULT 'open',
    priority        TINYINT      NOT NULL DEFAULT 5,  -- 1 (high) – 10 (low)
    notes           TEXT,
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_rc_transaction (transaction_id),
    KEY idx_rc_status (status),
    CONSTRAINT fk_rc_transaction FOREIGN KEY (transaction_id) REFERENCES transactions(id),
    CONSTRAINT fk_rc_analyst FOREIGN KEY (assigned_to) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─────────────────────────────────────────────────────────────────────────────
-- training_labels  (analyst decisions feed back into retraining)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE training_labels (
    id              CHAR(36)     NOT NULL DEFAULT (UUID()),
    transaction_id  CHAR(36)     NOT NULL,
    review_case_id  CHAR(36),
    label           ENUM('fraud','legit') NOT NULL,
    labeled_by      CHAR(36)     NOT NULL,
    notes           TEXT,
    source          ENUM('analyst','simulator','auto') NOT NULL DEFAULT 'analyst',
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_tl_transaction (transaction_id),
    CONSTRAINT fk_tl_transaction FOREIGN KEY (transaction_id) REFERENCES transactions(id),
    CONSTRAINT fk_tl_user FOREIGN KEY (labeled_by) REFERENCES users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─────────────────────────────────────────────────────────────────────────────
-- fraud_rules  (rules engine; cached in Redis with 30 s TTL)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE fraud_rules (
    id          CHAR(36)     NOT NULL DEFAULT (UUID()),
    name        VARCHAR(255) NOT NULL,
    description TEXT,
    rule_type   ENUM('velocity','amount','geo','device','custom') NOT NULL,
    conditions  JSON         NOT NULL,   -- rule DSL
    action      ENUM('block','review','flag') NOT NULL,
    priority    INT          NOT NULL DEFAULT 100,
    is_active   TINYINT(1)   NOT NULL DEFAULT 1,
    created_by  CHAR(36),
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_rule_name (name),
    CONSTRAINT fk_rule_user FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─────────────────────────────────────────────────────────────────────────────
-- score_thresholds  (review / block cutoffs per merchant or global)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE score_thresholds (
    id           CHAR(36)      NOT NULL DEFAULT (UUID()),
    merchant_id  CHAR(36),                    -- NULL = global default
    review_above DECIMAL(6,4)  NOT NULL DEFAULT 0.5000,
    block_above  DECIMAL(6,4)  NOT NULL DEFAULT 0.8000,
    updated_by   CHAR(36),
    updated_at   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_threshold_merchant (merchant_id),
    CONSTRAINT fk_thresh_merchant FOREIGN KEY (merchant_id) REFERENCES merchants(id) ON DELETE CASCADE,
    CONSTRAINT fk_thresh_user FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─────────────────────────────────────────────────────────────────────────────
-- model_versions  (MLflow-registered models; canary routing via traffic_pct)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE model_versions (
    id              CHAR(36)     NOT NULL DEFAULT (UUID()),
    version         VARCHAR(64)  NOT NULL,
    mlflow_run_id   VARCHAR(64),
    artifact_path   VARCHAR(512),
    stage           ENUM('staging','production','archived','shadow') NOT NULL DEFAULT 'staging',
    traffic_pct     TINYINT      NOT NULL DEFAULT 0,   -- 0-100 canary weight
    pr_auc          DECIMAL(6,4),
    recall_at_1fpr  DECIMAL(6,4),
    threshold       DECIMAL(6,4),
    metrics         JSON,
    promoted_by     CHAR(36),
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_model_version (version),
    CONSTRAINT fk_mv_user FOREIGN KEY (promoted_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─────────────────────────────────────────────────────────────────────────────
-- drift_reports  (Evidently drift check results)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE drift_reports (
    id              CHAR(36)     NOT NULL DEFAULT (UUID()),
    model_version   VARCHAR(64)  NOT NULL,
    report_date     DATE         NOT NULL,
    dataset_drift   TINYINT(1)   NOT NULL DEFAULT 0,
    drift_score     DECIMAL(6,4),
    feature_drift   JSON,                      -- per-feature drift scores
    n_samples       INT,
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_dr_date (report_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─────────────────────────────────────────────────────────────────────────────
-- dead_letter_events  (Kafka DLQ mirror in DB for auditability)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE dead_letter_events (
    id            CHAR(36)     NOT NULL DEFAULT (UUID()),
    topic         VARCHAR(255) NOT NULL,
    partition_key VARCHAR(255),
    payload       JSON         NOT NULL,
    error_message TEXT,
    retry_count   TINYINT      NOT NULL DEFAULT 0,
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_dle_topic (topic),
    KEY idx_dle_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─────────────────────────────────────────────────────────────────────────────
-- Default global threshold
-- ─────────────────────────────────────────────────────────────────────────────
INSERT INTO score_thresholds (id, merchant_id, review_above, block_above)
VALUES (UUID(), NULL, 0.5000, 0.8000);
