-- ============================================
-- ALTER WEIGHTS TABLE - ADD WEIGHING_STATION FIELD
-- ============================================
-- Purpose: Add weighing_station column to track which station was used for weight measurement
-- Required for: FG Label printing (Step 22) and reporting
-- Date: 2025
-- ============================================

-- Add weighing_station column to Weights table
ALTER TABLE Weights
ADD weighing_station VARCHAR(50) NULL;

-- Add index for performance (optional but recommended)
CREATE INDEX IX_Weights_WeighingStation ON Weights(weighing_station);

-- Add comment to document the column (SQL Server 2012+)
EXEC sp_addextendedproperty 
    @name = N'MS_Description', 
    @value = N'Weighing station identifier where the weight measurement was taken (e.g., WS-1, WS-2). Used for Step 4 (NET weight) and Step 20 (GROSS weight).', 
    @level0type = N'SCHEMA', @level0name = N'dbo',
    @level1type = N'TABLE',  @level1name = N'Weights',
    @level2type = N'COLUMN', @level2name = N'weighing_station';

-- Verification query (run after migration to confirm)
-- SELECT TOP 10 * FROM Weights ORDER BY recorded_at DESC;
