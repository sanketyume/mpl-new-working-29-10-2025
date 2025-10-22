-- Insert PENDING placeholder coil for direct start packing
-- This coil is used as a temporary placeholder when foreign key constraints require a coil_id
-- but the actual coil hasn't been scanned yet

IF NOT EXISTS (SELECT 1 FROM Coils WHERE coil_id = 'PENDING')
BEGIN
    INSERT INTO Coils (
        coil_id,
        customer,
        order_number,
        thickness,
        width,
        diameter,
        net_weight,
        gross_weight,
        status,
        created_at,
        updated_at
    )
    VALUES (
        'PENDING',
        'SYSTEM',
        'SYSTEM',
        0.0,
        0.0,
        0.0,
        0.0,
        0.0,
        'PENDING',
        GETDATE(),
        GETDATE()
    );
    
    PRINT 'PENDING coil placeholder created successfully';
END
ELSE
BEGIN
    PRINT 'PENDING coil placeholder already exists';
END
