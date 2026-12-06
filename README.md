# OrbiFlow

**A web-based business and project management platform for IT service
companies.**

OrbiFlow brings customer requests, project coordination, task
management, employee collaboration, and company communication together
in one centralized application.

------------------------------------------------------------------------

## Overview

IT service companies often manage customer requests, projects,
employees, and day-to-day communication across separate tools. This can
make it difficult to track responsibilities, follow project progress,
and keep everyone informed.

OrbiFlow is designed to organize these activities in one platform. It
provides role-based access so that each user can work with the features
relevant to their responsibilities.

## User Roles

OrbiFlow supports four main user roles:

  -----------------------------------------------------------------------
  Role                                Main responsibilities
  ----------------------------------- -----------------------------------
  **Business Owner**                  Oversees company operations,
                                      departments, people, projects, and
                                      company-level activities.

  **Manager**                         Coordinates departmental work,
                                      manages assigned project
                                      activities, and reviews employee
                                      submissions.

  **Employee**                        Views assigned work, updates task
                                      progress, submits completed work,
                                      and collaborates with the team.

  **Customer**                        Submits project requests and
                                      follows project-related information
                                      through the customer portal.
  -----------------------------------------------------------------------

Access to features is controlled according to the user's role and
permissions.

## Key Features

-   **Role-based access control** for Business Owners, Managers,
    Employees, and Customers.
-   **Organization management** for company departments and team
    structure.
-   **Project workflow management** to support customer requests and
    internal project coordination.
-   **Task management** for assigning, completing, submitting, and
    reviewing work.
-   **Customer portal** for customer-facing project interactions.
-   **Internal communication** to support collaboration between users.
-   **Real-time notifications** using Django Channels and WebSockets,
    alongside stored notification records.
-   **Notification priorities** to distinguish urgent, important, and
    general updates.
-   **Authentication and account management** for registered users.

> Feature availability and permissions depend on the current application
> configuration.

## Technology Stack

  Area                      Technologies
  ------------------------- -------------------------------------
  Backend                   Python, Django
  Database                  PostgreSQL
  Frontend                  HTML, CSS, JavaScript, Bootstrap
  Real-time communication   Django Channels, WebSockets
  API support               Django REST Framework
  Authentication support    Django authentication and SimpleJWT
  Version control           Git and GitHub

## Project Structure

The project is organized into Django apps. The main folders include:

``` text
OrbiFlow/
├── accounts/          # User accounts and authentication
├── careers/           # Careers and recruitment features
├── chat/              # Internal chat and WebSocket communication
├── config/             # Django settings, URL configuration, ASGI
├── core/               # Main pages and dashboard functionality
├── notifications/      # Notification records, views and WebSocket handling
├── organization/       # Company and department management
├── projects/           # Project and task management
├── static/             # CSS, JavaScript and other static assets
├── templates/          # Shared and app-specific HTML templates
├── media/              # User-uploaded files (created/configured at runtime)
├── manage.py
└── requirements.txt
```

The exact contents may change as the project develops.

## Getting Started

### Prerequisites

Install the following before running the project:

-   Python (use a version compatible with the project's dependencies)
-   PostgreSQL
-   Git

### 1. Clone the repository

``` bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd <YOUR_PROJECT_FOLDER>
```

Replace the placeholders with your repository URL and project folder
name.

### 2. Create and activate a virtual environment

**Windows PowerShell:**

``` powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 3. Install dependencies

``` bash
pip install -r requirements.txt
```

### 4. Configure PostgreSQL

Create a PostgreSQL database for OrbiFlow and configure the database
connection using the settings expected by your local
`config/settings.py` and environment configuration.

Do not commit database passwords, secret keys, or other credentials to
GitHub.

### 5. Apply database migrations

``` bash
python manage.py migrate
```

### 6. Create an administrator account if required

``` bash
python manage.py createsuperuser
```

Use this account only for administration and development tasks.
Application role-based access should be tested using the appropriate
OrbiFlow user accounts.

### 7. Run the development server

``` bash
python manage.py runserver
```

Open the local address shown in the terminal, normally:

``` text
http://127.0.0.1:8000/
```

For WebSocket-based features such as chat and real-time notifications,
run the application using an ASGI-capable development setup. The current
local channel-layer configuration may be suitable for single-process
development; production deployments should use an appropriate shared
channel layer such as Redis.

## Development Notes

-   Keep secrets and private environment files out of version control.
-   Do not commit the virtual environment, local database files, or
    user-uploaded private media.
-   Run Django's system check after making changes:

``` bash
python manage.py check
```

-   Create and apply migrations whenever model changes require them:

``` bash
python manage.py makemigrations
python manage.py migrate
```

-   Commit changes in focused, understandable units.

## Project Purpose

OrbiFlow is developed as a practical full-stack Django project to
demonstrate how a business-oriented application can bring together
role-based access, organizational workflows, project and task
coordination, customer interaction, and real-time communication.

## Future Improvements

Potential areas for further development include:

-   More comprehensive reporting and analytics.
-   Additional workflow automation.
-   Expanded customer and project communication tools.
-   Production deployment configuration, monitoring, and scaling.

## Author

**Amal P P**

GitHub: [amalpp2006as-ops](https://github.com/amalpp2006as-ops)

------------------------------------------------------------------------

*OrbiFlow --- Bringing people, projects, and business workflows
together.*
