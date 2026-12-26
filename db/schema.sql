-- Halcyon Systems helpdesk demo schema.
-- Only the tables the agent needs; the helpdesk deliberately has no salary table.

create table if not exists employees (
    employee_id       text primary key,
    full_name         text not null,
    work_email        text not null,
    personal_email    text,
    phone             text,
    pan               text,
    department        text not null,
    designation       text not null,
    manager_id        text references employees(employee_id),
    location          text not null,
    joined_on         date not null,
    employment_status text not null default 'confirmed',
    probation_end     date
);

create table if not exists leave_balances (
    employee_id text not null references employees(employee_id),
    leave_type  text not null,
    entitled    numeric(5, 2) not null,
    used        numeric(5, 2) not null default 0,
    primary key (employee_id, leave_type)
);

create table if not exists assets (
    asset_tag   text primary key,
    employee_id text not null references employees(employee_id),
    kind        text not null,
    model       text not null,
    issued_on   date not null
);

create table if not exists tickets (
    ticket_id   text primary key,
    employee_id text not null references employees(employee_id),
    category    text not null,
    priority    text not null check (priority in ('P1', 'P2', 'P3', 'P4')),
    summary     text not null,
    status      text not null default 'open' check (status in ('open', 'in_progress', 'resolved')),
    created_at  timestamptz not null default now()
);

create index if not exists tickets_employee_idx on tickets (employee_id, created_at desc);
