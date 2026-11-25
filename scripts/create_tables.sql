-- 1. Owner
CREATE TABLE Owner (
    owner_id INTEGER PRIMARY KEY,
    owner_name TEXT NOT NULL,
    phone TEXT
);

-- 2. Pet
CREATE TABLE Pet (
    pet_id INTEGER PRIMARY KEY,
    pet_name TEXT,
    species TEXT NOT NULL,
    owner_id INTEGER,
    FOREIGN KEY (owner_id) REFERENCES Owner(owner_id)
);

-- 3. Veterinarian
CREATE TABLE Veterinarian (
    vet_id INTEGER PRIMARY KEY,
    vet_name TEXT NOT NULL,
    specialty TEXT
);

-- 4. Appointment
CREATE TABLE Appointment (
    app_id INTEGER PRIMARY KEY,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    status TEXT NOT NULL
        CHECK (status IN ('completed', 'canceled')),
    pet_id INTEGER NOT NULL,
    vet_id INTEGER NOT NULL,

    CHECK (end_time > start_time),
    FOREIGN KEY (pet_id) REFERENCES Pet(pet_id),
    FOREIGN KEY (vet_id) REFERENCES Veterinarian(vet_id)
);

-- 5. Service
CREATE TABLE Service (
    service_id INTEGER PRIMARY KEY,
    service_name TEXT NOT NULL,
    category TEXT
);

-- 6. AppointmentService
CREATE TABLE AppointmentService (
    app_id INTEGER NOT NULL,
    service_id INTEGER NOT NULL,
    actual_fee REAL NOT NULL
        CHECK (actual_fee >= 0),

    PRIMARY KEY (app_id, service_id),
    FOREIGN KEY (app_id) REFERENCES Appointment(app_id),
    FOREIGN KEY (service_id) REFERENCES Service(service_id)
);
