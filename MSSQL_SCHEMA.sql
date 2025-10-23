-- ============================================
-- MS SQL Server Schema for Coil Packing System
-- Equivalent to MongoDB Schema
-- ============================================

-- Create Database
CREATE DATABASE CoilPackingSystem;
GO

USE CoilPackingSystem;
GO

-- ============================================
-- 1. USERS TABLE
-- ============================================
CREATE TABLE Users (
    id VARCHAR(50) PRIMARY KEY,
    username VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL CHECK (role IN ('ADMIN', 'PLANNER', 'OPERATOR', 'MANAGER', 'SUPERVISOR')),
    full_name NVARCHAR(200) NOT NULL,
    status VARCHAR(20) DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'INACTIVE', 'SUSPENDED')),
    created_at DATETIME2 DEFAULT GETUTCDATE(),
    updated_at DATETIME2 DEFAULT GETUTCDATE(),
    INDEX IX_Users_Username (username),
    INDEX IX_Users_Role (role)
);

-- ============================================
-- 2. PASSWORD_HISTORY TABLE
-- ============================================
CREATE TABLE PasswordHistory (
    id INT IDENTITY(1,1) PRIMARY KEY,
    user_id VARCHAR(50) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    changed_at DATETIME2 DEFAULT GETUTCDATE(),
    FOREIGN KEY (user_id) REFERENCES Users(id) ON DELETE CASCADE,
    INDEX IX_PasswordHistory_UserId (user_id)
);

-- ============================================
-- 3. AUDIT_LOGS TABLE
-- ============================================
CREATE TABLE AuditLogs (
    id INT IDENTITY(1,1) PRIMARY KEY,
    user_id VARCHAR(50) NOT NULL,
    action VARCHAR(100) NOT NULL,
    entity_type VARCHAR(50),
    entity_id VARCHAR(100),
    details NVARCHAR(MAX), -- JSON
    timestamp DATETIME2 DEFAULT GETUTCDATE(),
    ip_address VARCHAR(50),
    FOREIGN KEY (user_id) REFERENCES Users(id),
    INDEX IX_AuditLogs_UserId (user_id),
    INDEX IX_AuditLogs_Timestamp (timestamp),
    INDEX IX_AuditLogs_Action (action)
);

-- ============================================
-- 4. SHIFTS TABLE
-- ============================================
CREATE TABLE Shifts (
    id INT IDENTITY(1,1) PRIMARY KEY,
    name VARCHAR(50) UNIQUE NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    is_active BIT DEFAULT 1,
    created_at DATETIME2 DEFAULT GETUTCDATE(),
    updated_at DATETIME2 DEFAULT GETUTCDATE(),
    INDEX IX_Shifts_Name (name)
);

-- ============================================
-- 5. SHIFT_SETTINGS TABLE
-- ============================================
CREATE TABLE ShiftSettings (
    id INT IDENTITY(1,1) PRIMARY KEY,
    setting_key VARCHAR(100) UNIQUE NOT NULL,
    setting_value NVARCHAR(MAX), -- JSON
    description NVARCHAR(500),
    updated_at DATETIME2 DEFAULT GETUTCDATE(),
    updated_by VARCHAR(50),
    FOREIGN KEY (updated_by) REFERENCES Users(id)
);

-- ============================================
-- 6. PACKING_STYLES TABLE
-- ============================================
CREATE TABLE PackingStyles (
    id VARCHAR(50) PRIMARY KEY,
    code VARCHAR(50) UNIQUE NOT NULL,
    name NVARCHAR(200) NOT NULL,
    description NVARCHAR(500),
    materials NVARCHAR(MAX), -- JSON array
    created_at DATETIME2 DEFAULT GETUTCDATE(),
    updated_at DATETIME2 DEFAULT GETUTCDATE(),
    INDEX IX_PackingStyles_Code (code)
);

-- ============================================
-- 7. COILS TABLE
-- ============================================
CREATE TABLE Coils (
    id VARCHAR(50) PRIMARY KEY,
    coil_id VARCHAR(100) UNIQUE NOT NULL,
    od DECIMAL(10,2),
    id_value DECIMAL(10,2),
    net_weight DECIMAL(12,3),
    gross_weight DECIMAL(12,3),
    created_at DATETIME2 DEFAULT GETUTCDATE(),
    INDEX IX_Coils_CoilId (coil_id)
);

-- ============================================
-- 8. STATIONS TABLE
-- ============================================
CREATE TABLE Stations (
    id VARCHAR(50) PRIMARY KEY,
    mpl VARCHAR(20) NOT NULL,
    station_code VARCHAR(50) NOT NULL,
    name NVARCHAR(200),
    state VARCHAR(20) DEFAULT 'IDLE' CHECK (state IN ('IDLE', 'OCCUPIED', 'MAINTENANCE', 'COMPLETED')),
    current_work_order_id VARCHAR(50),
    barcode VARCHAR(100) UNIQUE,
    created_at DATETIME2 DEFAULT GETUTCDATE(),
    updated_at DATETIME2 DEFAULT GETUTCDATE(),
    CONSTRAINT UQ_Station_MPL_Code UNIQUE (mpl, station_code),
    INDEX IX_Stations_MPL (mpl),
    INDEX IX_Stations_State (state),
    INDEX IX_Stations_Barcode (barcode)
);

-- ============================================
-- 9. WORK_ORDERS TABLE
-- ============================================
CREATE TABLE WorkOrders (
    id VARCHAR(50) PRIMARY KEY,
    coil_id VARCHAR(100) NOT NULL,
    assigned_mpl VARCHAR(20),
    assigned_station VARCHAR(50),
    assigned_shift VARCHAR(50),
    packing_style_code VARCHAR(50),
    packing_status VARCHAR(20) DEFAULT 'PENDING' CHECK (packing_status IN ('PENDING', 'IN_PROGRESS', 'PAUSED', 'COMPLETED', 'ABORTED')),
    current_step INT DEFAULT 1,
    started_at DATETIME2,
    completed_at DATETIME2,
    started_by VARCHAR(50),
    fg_label_number VARCHAR(100),
    created_at DATETIME2 DEFAULT GETUTCDATE(),
    updated_at DATETIME2 DEFAULT GETUTCDATE(),
    FOREIGN KEY (started_by) REFERENCES Users(id),
    FOREIGN KEY (packing_style_code) REFERENCES PackingStyles(code),
    INDEX IX_WorkOrders_CoilId (coil_id),
    INDEX IX_WorkOrders_MPL (assigned_mpl),
    INDEX IX_WorkOrders_Status (packing_status),
    INDEX IX_WorkOrders_FGLabel (fg_label_number)
);

-- ============================================
-- 10. STEP_EXECUTIONS TABLE
-- ============================================
CREATE TABLE StepExecutions (
    id INT IDENTITY(1,1) PRIMARY KEY,
    work_order_id VARCHAR(50) NOT NULL,
    step_number INT NOT NULL,
    executed_at DATETIME2 DEFAULT GETUTCDATE(),
    executed_by VARCHAR(50),
    validation_passed BIT,
    validation_results NVARCHAR(MAX), -- JSON
    notes NVARCHAR(MAX),
    supervisor_override BIT DEFAULT 0,
    override_by VARCHAR(50),
    override_reason NVARCHAR(500),
    FOREIGN KEY (work_order_id) REFERENCES WorkOrders(id) ON DELETE CASCADE,
    FOREIGN KEY (executed_by) REFERENCES Users(id),
    FOREIGN KEY (override_by) REFERENCES Users(id),
    CONSTRAINT UQ_StepExecution UNIQUE (work_order_id, step_number),
    INDEX IX_StepExecutions_WorkOrderId (work_order_id),
    INDEX IX_StepExecutions_StepNumber (step_number)
);

-- ============================================
-- 11. SCANS TABLE
-- ============================================
CREATE TABLE Scans (
    id INT IDENTITY(1,1) PRIMARY KEY,
    work_order_id VARCHAR(50) NOT NULL,
    step_number INT NOT NULL,
    scan_type VARCHAR(50),
    barcode VARCHAR(200) NOT NULL,
    scanned_at DATETIME2 DEFAULT GETUTCDATE(),
    scanned_by VARCHAR(50),
    sequence_number INT, -- For multi-scan steps
    FOREIGN KEY (work_order_id) REFERENCES WorkOrders(id) ON DELETE CASCADE,
    FOREIGN KEY (scanned_by) REFERENCES Users(id),
    INDEX IX_Scans_WorkOrderId (work_order_id),
    INDEX IX_Scans_StepNumber (step_number),
    INDEX IX_Scans_Barcode (barcode)
);

-- ============================================
-- 12. PHOTOS TABLE
-- ============================================
CREATE TABLE Photos (
    id INT IDENTITY(1,1) PRIMARY KEY,
    work_order_id VARCHAR(50) NOT NULL,
    step_number INT NOT NULL,
    file_path VARCHAR(500) NOT NULL,
    file_name VARCHAR(255),
    uploaded_at DATETIME2 DEFAULT GETUTCDATE(),
    uploaded_by VARCHAR(50),
    FOREIGN KEY (work_order_id) REFERENCES WorkOrders(id) ON DELETE CASCADE,
    FOREIGN KEY (uploaded_by) REFERENCES Users(id),
    INDEX IX_Photos_WorkOrderId (work_order_id),
    INDEX IX_Photos_StepNumber (step_number)
);

-- ============================================
-- 13. WEIGHTS TABLE
-- ============================================
CREATE TABLE Weights (
    id INT IDENTITY(1,1) PRIMARY KEY,
    work_order_id VARCHAR(50) NOT NULL,
    step_number INT NOT NULL,
    weight_type VARCHAR(20) NOT NULL CHECK (weight_type IN ('NET', 'GROSS')),
    weight_value DECIMAL(12,3) NOT NULL,
    weighing_station VARCHAR(50),  -- Weighing station identifier (e.g., WS-1, WS-2) - Added for FG Label and reporting
    tolerance_min DECIMAL(12,3),
    tolerance_max DECIMAL(12,3),
    within_tolerance BIT,
    supervisor_override BIT DEFAULT 0,
    recorded_at DATETIME2 DEFAULT GETUTCDATE(),
    recorded_by VARCHAR(50),
    is_superseded BIT DEFAULT 0,  -- Flag to mark old records when step is re-executed
    superseded_at DATETIME2,  -- Timestamp when record was superseded
    FOREIGN KEY (work_order_id) REFERENCES WorkOrders(id) ON DELETE CASCADE,
    FOREIGN KEY (recorded_by) REFERENCES Users(id),
    INDEX IX_Weights_WorkOrderId (work_order_id),
    INDEX IX_Weights_WeightType (weight_type),
    INDEX IX_Weights_WeighingStation (weighing_station)
);

-- ============================================
-- 14. FG_LABELS TABLE
-- ============================================
CREATE TABLE FGLabels (
    id INT IDENTITY(1,1) PRIMARY KEY,
    work_order_id VARCHAR(50) NOT NULL,
    fg_label_number VARCHAR(100) UNIQUE NOT NULL,
    coil_id VARCHAR(100) NOT NULL,
    net_weight DECIMAL(12,3),
    gross_weight DECIMAL(12,3),
    od DECIMAL(10,2),
    id_value DECIMAL(10,2),
    packing_style_code VARCHAR(50),
    generated_at DATETIME2 DEFAULT GETUTCDATE(),
    generated_by VARCHAR(50),
    printed BIT DEFAULT 0,
    printed_at DATETIME2,
    FOREIGN KEY (work_order_id) REFERENCES WorkOrders(id) ON DELETE CASCADE,
    FOREIGN KEY (generated_by) REFERENCES Users(id),
    INDEX IX_FGLabels_LabelNumber (fg_label_number),
    INDEX IX_FGLabels_CoilId (coil_id)
);

GO

-- ============================================
-- STORED PROCEDURES
-- ============================================

-- Get Current Active Shift
CREATE PROCEDURE GetCurrentShift
AS
BEGIN
    DECLARE @CurrentTime TIME = CONVERT(TIME, GETUTCDATE());
    
    SELECT TOP 1 *
    FROM Shifts
    WHERE is_active = 1
    AND (
        (start_time <= end_time AND @CurrentTime BETWEEN start_time AND end_time)
        OR
        (start_time > end_time AND (@CurrentTime >= start_time OR @CurrentTime <= end_time))
    )
    ORDER BY 
        CASE 
            WHEN start_time <= end_time 
            THEN ABS(DATEDIFF(MINUTE, @CurrentTime, start_time))
            ELSE ABS(DATEDIFF(MINUTE, @CurrentTime, start_time))
        END;
END;
GO

-- Get Work Order with Complete Data
CREATE PROCEDURE GetWorkOrderComplete
    @WorkOrderId VARCHAR(50)
AS
BEGIN
    -- Work Order
    SELECT * FROM WorkOrders WHERE id = @WorkOrderId;
    
    -- Step Executions
    SELECT * FROM StepExecutions 
    WHERE work_order_id = @WorkOrderId 
    ORDER BY step_number;
    
    -- Scans
    SELECT * FROM Scans 
    WHERE work_order_id = @WorkOrderId 
    ORDER BY step_number, sequence_number;
    
    -- Photos
    SELECT * FROM Photos 
    WHERE work_order_id = @WorkOrderId 
    ORDER BY step_number, uploaded_at;
    
    -- Weights
    SELECT * FROM Weights 
    WHERE work_order_id = @WorkOrderId 
    ORDER BY step_number;
    
    -- FG Label
    SELECT * FROM FGLabels 
    WHERE work_order_id = @WorkOrderId;
END;
GO

-- ============================================
-- VIEWS
-- ============================================

-- Dashboard Statistics View
CREATE VIEW vw_DashboardStats AS
SELECT 
    COUNT(CASE WHEN packing_status = 'IN_PROGRESS' THEN 1 END) as active_packings,
    COUNT(CASE WHEN packing_status = 'COMPLETED' AND CAST(completed_at AS DATE) = CAST(GETUTCDATE() AS DATE) THEN 1 END) as completed_today,
    COUNT(CASE WHEN packing_status = 'PAUSED' THEN 1 END) as paused_packings,
    COUNT(CASE WHEN packing_status = 'PENDING' THEN 1 END) as pending_packings
FROM WorkOrders;
GO

-- Station Status View
CREATE VIEW vw_StationStatus AS
SELECT 
    s.id,
    s.mpl,
    s.station_code,
    s.name,
    s.state,
    s.current_work_order_id,
    w.coil_id,
    w.current_step,
    w.packing_status
FROM Stations s
LEFT JOIN WorkOrders w ON s.current_work_order_id = w.id;
GO

-- ============================================
-- TRIGGERS
-- ============================================

-- Update WorkOrders.updated_at on changes
CREATE TRIGGER trg_WorkOrders_UpdatedAt
ON WorkOrders
AFTER UPDATE
AS
BEGIN
    UPDATE WorkOrders
    SET updated_at = GETUTCDATE()
    FROM WorkOrders w
    INNER JOIN inserted i ON w.id = i.id;
END;
GO

-- Update Users.updated_at on changes
CREATE TRIGGER trg_Users_UpdatedAt
ON Users
AFTER UPDATE
AS
BEGIN
    UPDATE Users
    SET updated_at = GETUTCDATE()
    FROM Users u
    INNER JOIN inserted i ON u.id = i.id;
END;
GO

-- ============================================
-- INDEXES FOR PERFORMANCE
-- ============================================

CREATE INDEX IX_WorkOrders_CreatedAt ON WorkOrders(created_at DESC);
CREATE INDEX IX_StepExecutions_ExecutedAt ON StepExecutions(executed_at DESC);
CREATE INDEX IX_AuditLogs_EntityType_EntityId ON AuditLogs(entity_type, entity_id);

GO

-- ============================================
-- DEFAULT DATA SEED
-- ============================================

-- Insert Default Shifts
INSERT INTO Shifts (name, start_time, end_time, is_active) VALUES
('Morning', '06:00:00', '14:00:00', 1),
('Afternoon', '14:00:00', '22:00:00', 1),
('Night', '22:00:00', '06:00:00', 1);

-- Insert Default Packing Styles
INSERT INTO PackingStyles (id, code, name, description, materials) VALUES
('style-dom1', 'DOM1', 'Domestic Standard', 'Standard domestic packing', 
'[{"item":"Wrapping Paper","uom":"sheets","quantity":2},{"item":"Metal Jacket","uom":"pcs","quantity":1}]'),
('style-exp1', 'EXP1', 'Export Standard', 'Standard export packing',
'[{"item":"Wrapping Paper","uom":"sheets","quantity":3},{"item":"Metal Jacket","uom":"pcs","quantity":1},{"item":"VCI Film","uom":"meters","quantity":10}]');

-- Insert Default Stations (MPL1)
INSERT INTO Stations (id, mpl, station_code, name, state, barcode) VALUES
('station-mpl1-mps20', 'MPL1', 'MPS20', 'Main Packing Station 20', 'IDLE', 'MPL1 MPS20'),
('station-mpl1-mps21', 'MPL1', 'MPS21', 'Main Packing Station 21', 'IDLE', 'MPL1 MPS21');

-- Insert Default Stations (MPL2)
INSERT INTO Stations (id, mpl, station_code, name, state, barcode) VALUES
('station-mpl2-mps20', 'MPL2', 'MPS20', 'Main Packing Station 20', 'IDLE', 'MPL2 MPS20'),
('station-mpl2-mps21', 'MPL2', 'MPS21', 'Main Packing Station 21', 'IDLE', 'MPL2 MPS21');

-- Insert Default Stations (MPL3)
INSERT INTO Stations (id, mpl, station_code, name, state, barcode) VALUES
('station-mpl3-mps20', 'MPL3', 'MPS20', 'Main Packing Station 20', 'IDLE', 'MPL3 MPS20'),
('station-mpl3-mps21', 'MPL3', 'MPS21', 'Main Packing Station 21', 'IDLE', 'MPL3 MPS21');

GO

PRINT 'MS SQL Server schema created successfully!';
PRINT 'Note: User passwords should be seeded using application logic with bcrypt hashing';
