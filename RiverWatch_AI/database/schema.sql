-- RiverWatch AI - MySQL 8.0 Database Schema
-- Three-Layer Government Disaster-Management Platform

CREATE DATABASE IF NOT EXISTS riverwatch_ai
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE riverwatch_ai;

-- 1. Authorized Government Employees & Administrators
CREATE TABLE IF NOT EXISTS Users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    employee_id VARCHAR(50) NOT NULL UNIQUE,
    full_name VARCHAR(150) NOT NULL,
    email VARCHAR(190) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    department VARCHAR(150) NOT NULL,
    role ENUM('Administrator', 'Government Employee') NOT NULL DEFAULT 'Government Employee',
    account_status ENUM('Active', 'Deactivated') NOT NULL DEFAULT 'Active',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_users_role_status (role, account_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 2. Satellite Analysis & Flood Vulnerability Assessment Records
CREATE TABLE IF NOT EXISTS Analysis_Records (
    analysis_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    locality VARCHAR(200) NOT NULL,
    uploaded_image_path VARCHAR(500) NOT NULL,
    analysis_date TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    analysis_status ENUM(
        'Completed',
        'Model Unavailable',
        'Partial Data',
        'Failed',
        'Verified',
        'Disputed'
    ) NOT NULL DEFAULT 'Completed',
    encroachment_result_path VARCHAR(500) NULL,
    flood_risk_result_path VARCHAR(500) NULL,
    report_path VARCHAR(500) NULL,
    -- Auxiliary artifact paths & verification audit metadata
    river_mask_path VARCHAR(500) NULL,
    builtup_mask_path VARCHAR(500) NULL,
    metadata_json_path VARCHAR(500) NULL,
    verification_status ENUM('Pending Verification', 'Verified', 'Disputed') NOT NULL DEFAULT 'Pending Verification',
    verified_by INT NULL,
    verified_at TIMESTAMP NULL,
    verification_notes TEXT NULL,
    CONSTRAINT fk_analysis_user
        FOREIGN KEY (user_id) REFERENCES Users(user_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_analysis_verifier
        FOREIGN KEY (verified_by) REFERENCES Users(user_id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    INDEX idx_analysis_date (analysis_date DESC),
    INDEX idx_analysis_locality (locality),
    INDEX idx_analysis_status (analysis_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3. Immutable Employee & System Activity Audit Logs
CREATE TABLE IF NOT EXISTS Activity_Logs (
    log_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    action VARCHAR(500) NOT NULL,
    timestamp TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_activity_user
        FOREIGN KEY (user_id) REFERENCES Users(user_id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    INDEX idx_activity_timestamp (timestamp DESC),
    INDEX idx_activity_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 4. Authority Contact & Emergency Escalation Submissions
CREATE TABLE IF NOT EXISTS Contact_Inquiries (
    inquiry_id INT AUTO_INCREMENT PRIMARY KEY,
    sender_name VARCHAR(150) NOT NULL,
    sender_email VARCHAR(190) NOT NULL,
    department_or_district VARCHAR(150) NOT NULL,
    urgency ENUM('Standard', 'Priority', 'Emergency') NOT NULL DEFAULT 'Standard',
    subject VARCHAR(255) NOT NULL,
    message TEXT NOT NULL,
    submitted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_contact_submitted (submitted_at DESC)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
