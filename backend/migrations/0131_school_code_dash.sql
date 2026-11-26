-- EduSync V2, lot 4d — the State's school code keeps its dash (owner, 2026-11-26: « dans le code il y a toujours eu le tiret,
-- par exemple 7-710625 »). Digits and capital letters in groups joined by single dashes, 16 characters at most.
ALTER TABLE schools DROP CONSTRAINT IF EXISTS schools_mineduc_code_digits;
ALTER TABLE schools ADD CONSTRAINT schools_mineduc_code_digits
  CHECK (mineduc_code IS NULL OR (mineduc_code ~ '^[0-9A-Z]+(-[0-9A-Z]+)*$' AND length(mineduc_code) <= 16));
