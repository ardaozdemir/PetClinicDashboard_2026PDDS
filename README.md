# Veterinary Clinic Operations Dashboard

## Project Overview

This project aims to develop an interactive, data-driven dashboard for a fictional single-location veterinary clinic that provides consultations, treatments, and other veterinary services.

The dashboard is designed to help clinic managers make **tactical decisions about weekly appointment scheduling and veterinarian coverage**, based on historical appointment demand, service mix, and workload distribution.

- **Target User:** Clinic manager responsible for weekly scheduling and resource allocation.
- **Decision:** Whether and how to adjust next week's appointment slots and veterinarian coverage.
- **Decision Level:** Tactical — short-term resource allocation and weekly planning.

## Dataset

The project will use **synthetic veterinary clinic data covering January–October 2026**, including:

- Pet and owner information
- Appointment records
- Veterinarian assignments
- Veterinary services and associated fees

The dataset will be designed to reflect plausible weekday, hourly, and seasonal demand patterns.

All data are fictional and generated for educational purposes. No real veterinary clinic or patient records are used.

## Dashboard Questions

The dashboard will address four complementary questions:

1. **Peak Appointment Periods:** Which weekdays and appointment start hours have the highest completed-visit volume?
2. **Service Demand:** Which service categories are most frequently performed and generate the highest gross fees?
3. **Veterinarian Workload:** How are completed appointments distributed across veterinarians and weekdays?
4. **Patient Mix:** Which pet species account for the most completed appointments?

Together, these questions aim to support appointment capacity planning and veterinarian workload allocation.

## Tech Stack

- **Python** — Application development and data processing
- **SQLite** — Relational database management
- **pandas** — Data manipulation and aggregation
- **Plotly** — Interactive data visualizations
- **Dash** — Dashboard application framework

## Project Structure

```text
pet-clinic-dashboard/
├── data/               # SQLite database and synthetic data
├── scripts/            # Database creation and data preparation
├── assets/             # Static assets
├── docs/               # ERD and project documentation
├── app.py              # Main Dash application
├── requirements.txt    # Python dependencies
├── .gitignore          # Git exclusion rules
└── README.md           # Project documentation
```

## Getting Started

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Run the Dashboard

Once the application is implemented, run:

```bash
python app.py
```

The dashboard will be accessible locally through the address displayed in the terminal.

*Note: Setup instructions will be updated as development progresses.*

## Team

**Team 04 — Programming for Data-driven Systems (PDDS), 2026**

- Arda
- Austine
- Eileen
- Enrico

## Data Source

This project uses a synthetic dataset created for educational purposes. The database structure and simulated records are designed to support the dashboard's analytical questions.

No real veterinary clinic records, personal information, or medical conclusions are involved.