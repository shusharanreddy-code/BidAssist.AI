-- ============================================================================
-- BidAssist AI - MySQL Schema Integration Script
-- ============================================================================
-- IMPORTANT:
-- Run this script on your existing "AI-Powered Integrated Bid Compliance
-- Verification Platform" MySQL database.
-- All statements use CREATE TABLE IF NOT EXISTS to avoid duplicating tables.
--
-- Prerequisites (expected in your existing platform database):
--   - users(id, ...)
--   - tenders(id, user_id, tender_code, title, ...)
--   - uploaded_documents(id, user_id, tender_id, file_name, file_path, ...)
--
-- Note on Foreign Keys:
-- If your existing `users.id`, `tenders.id`, or `uploaded_documents.id` use
-- BIGINT instead of INT, update the column types below to match before adding
-- the FOREIGN KEY constraints.
-- ============================================================================

CREATE TABLE IF NOT EXISTS chatbot_conversations (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    tender_id INT NULL,
    title VARCHAR(255) NOT NULL DEFAULT 'New BidAssist Conversation',
    language VARCHAR(10) NOT NULL DEFAULT 'en',
    is_cleared TINYINT(1) NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_conv_user_updated (user_id, is_cleared, updated_at),
    INDEX idx_conv_tender (tender_id)
    -- Optional FK if your existing tables match INT PRIMARY KEY on InnoDB:
    -- , CONSTRAINT fk_conv_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    -- , CONSTRAINT fk_conv_tender FOREIGN KEY (tender_id) REFERENCES tenders(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS chatbot_messages (
    id INT AUTO_INCREMENT PRIMARY KEY,
    conversation_id INT NOT NULL,
    user_id INT NOT NULL,
    role ENUM('user', 'assistant', 'system') NOT NULL,
    content LONGTEXT NOT NULL,
    language VARCHAR(10) NOT NULL DEFAULT 'en',
    intent VARCHAR(64) NULL,
    compliance_status VARCHAR(64) NULL,
    is_error TINYINT(1) NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_msg_conv_created (conversation_id, created_at),
    INDEX idx_msg_user (user_id),
    CONSTRAINT fk_msg_conversation
        FOREIGN KEY (conversation_id) REFERENCES chatbot_conversations(id)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS document_embeddings (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    tender_id INT NULL,
    document_id INT NULL,
    document_name VARCHAR(255) NOT NULL,
    chunk_index INT NOT NULL,
    page_number INT NULL,
    section_title VARCHAR(255) NULL,
    chunk_text LONGTEXT NOT NULL,
    chunk_hash VARCHAR(64) NOT NULL,
    embedding_json LONGTEXT NULL,
    embedding_model VARCHAR(120) NOT NULL DEFAULT 'local-tfidf',
    vector_id VARCHAR(128) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_doc_chunk_vector (vector_id),
    INDEX idx_emb_user_tender (user_id, tender_id),
    INDEX idx_emb_doc (document_id),
    INDEX idx_emb_hash (chunk_hash)
    -- Optional FK if your existing uploaded_documents table matches INT:
    -- , CONSTRAINT fk_emb_doc FOREIGN KEY (document_id) REFERENCES uploaded_documents(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS chatbot_sources (
    id INT AUTO_INCREMENT PRIMARY KEY,
    message_id INT NOT NULL,
    conversation_id INT NOT NULL,
    user_id INT NOT NULL,
    tender_id INT NULL,
    document_id INT NULL,
    document_name VARCHAR(255) NOT NULL,
    page_number INT NULL,
    section_title VARCHAR(255) NULL,
    excerpt TEXT NULL,
    relevance_score DECIMAL(6, 4) NOT NULL DEFAULT 0.0000,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_src_msg (message_id),
    INDEX idx_src_conv_user (conversation_id, user_id),
    CONSTRAINT fk_src_message
        FOREIGN KEY (message_id) REFERENCES chatbot_messages(id)
        ON DELETE CASCADE,
    CONSTRAINT fk_src_conversation
        FOREIGN KEY (conversation_id) REFERENCES chatbot_conversations(id)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
