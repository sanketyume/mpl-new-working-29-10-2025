-- Add materials column to PackingStyles table
-- This column stores Bill of Packing Materials (BOPM) as JSON

USE MPLPackingSystem;
GO

-- Check if column exists before adding
IF NOT EXISTS (
    SELECT * FROM INFORMATION_SCHEMA.COLUMNS 
    WHERE TABLE_NAME = 'PackingStyles' AND COLUMN_NAME = 'materials'
)
BEGIN
    ALTER TABLE PackingStyles 
    ADD materials NVARCHAR(MAX) NULL;
    
    PRINT 'Column materials added successfully to PackingStyles table';
END
ELSE
BEGIN
    PRINT 'Column materials already exists in PackingStyles table';
END
GO
