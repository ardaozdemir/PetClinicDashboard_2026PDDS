-- Original six tables, in foreign key dependency order.
CREATE TABLE "Owner" (
	"owner_id"	INTEGER NOT NULL UNIQUE,
	"owner_name"	TEXT,
	"phone"	INTEGER,
	PRIMARY KEY("owner_id")
);

CREATE TABLE "Pet" (
	"pet_id"	INTEGER NOT NULL UNIQUE,
	"pet_name"	TEXT,
	"species"	TEXT,
	"owner_id"	INTEGER,
	PRIMARY KEY("pet_id"),
	FOREIGN KEY("owner_id") REFERENCES "Owner"("owner_id")
);

CREATE TABLE "Veterinarian" (
	"vet_id"	INTEGER NOT NULL UNIQUE,
	"vet_name"	TEXT,
	"specialty"	TEXT,
	"animals"	TEXT,
	PRIMARY KEY("vet_id")
);

CREATE TABLE "Appointment" (
	"app_id"	INTEGER NOT NULL UNIQUE,
	"start_time"	TEXT,
	"end_time"	TEXT,
	"status"	TEXT,
	"pet_id"	INTEGER,
	"vet_id"	INTEGER,
	PRIMARY KEY("app_id"),
	FOREIGN KEY("pet_id") REFERENCES "Pet"("pet_id"),
	FOREIGN KEY("vet_id") REFERENCES "Veterinarian"("vet_id")
);

CREATE TABLE "Service" (
	"service_id"	INTEGER NOT NULL UNIQUE,
	"service_name"	TEXT,
	"category"	TEXT,
	PRIMARY KEY("service_id")
);

CREATE TABLE "AppointmentService" (
	"app_id"	INTEGER,
	"service_id"	INTEGER,
	"actual_fee"	TEXT,
	PRIMARY KEY("app_id","service_id"),
	FOREIGN KEY("app_id") REFERENCES "Appointment"("app_id"),
	FOREIGN KEY("service_id") REFERENCES "Service"("service_id")
);
