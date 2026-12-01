-- Retire only the exact historical shared administrator seed; preserve other credentials and rights.
UPDATE dbo.Users
SET PasswordHash=N'!MOIT_UNPROVISIONED!', PasswordSalt=NULL, IsActive=0
WHERE Username=N'admin' AND PasswordHash=N'mXzUZnnUMX8ifHcO2/nBHOPxNcq9K7PYu6I0AThukdM='
AND PasswordSalt=N'ABEiM0RVZneImaq7zN3u/w==';
