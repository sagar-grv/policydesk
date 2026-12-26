-- Demo data. Names, emails and identifiers are fictional.

insert into employees (employee_id, full_name, work_email, personal_email, phone, pan, department, designation, manager_id, location, joined_on, employment_status, probation_end) values
  ('E101', 'Aarav Mehta',     'aarav.mehta@halcyon.example',     'aarav.mehta91@gmail.example',  '+91 98200 41123', 'AKQPM1234F', 'Engineering', 'Senior Backend Engineer', 'E105', 'Bengaluru', '2023-05-15', 'confirmed', null),
  ('E102', 'Diya Sharma',     'diya.sharma@halcyon.example',     'diya.sharma07@gmail.example',  '+91 99870 55214', 'BJXPS7781K', 'Engineering', 'Frontend Engineer',       'E105', 'Bengaluru', '2024-02-01', 'confirmed', null),
  ('E103', 'Kabir Nair',      'kabir.nair@halcyon.example',      'kabir.nair.nk@gmail.example',  '+91 98110 77452', 'CMRPN2245Q', 'Data',        'Data Scientist',          'E106', 'Delhi',     '2024-08-12', 'confirmed', null),
  ('E104', 'Meera Iyer',      'meera.iyer@halcyon.example',      'meera.iyer.design@gmail.example','+91 90040 31877','DQTPI9912W', 'Design',      'Product Designer',        'E107', 'Bengaluru', '2025-01-06', 'confirmed', null),
  ('E105', 'Rohan Deshpande', 'rohan.deshpande@halcyon.example', 'rohan.deshpande@gmail.example','+91 98670 20934', 'ERTPD5567L', 'Engineering', 'Engineering Manager',     'E108', 'Bengaluru', '2021-11-02', 'confirmed', null),
  ('E106', 'Ananya Rao',      'ananya.rao@halcyon.example',      'ananya.rao.ds@gmail.example',  '+91 91770 66541', 'FSVPR3388N', 'Data',        'Data Lead',               'E108', 'Hyderabad', '2022-03-21', 'confirmed', null),
  ('E107', 'Nikhil Verma',    'nikhil.verma@halcyon.example',    'nikhil.verma.ux@gmail.example','+91 98990 14203', 'GTWPV7714J', 'Design',      'Design Lead',             'E108', 'Bengaluru', '2022-07-18', 'confirmed', null),
  ('E108', 'Priya Kulkarni',  'priya.kulkarni@halcyon.example',  'priya.kulkarni.hr@gmail.example','+91 98330 87612','HXYPK4429M', 'People Ops', 'Head of People Ops',      null,    'Mumbai',    '2020-09-01', 'confirmed', null),
  ('E109', 'Ishaan Patel',    'ishaan.patel@halcyon.example',    'ishaan.patel.fin@gmail.example','+91 99200 45671', 'JZAPP8830B', 'Finance',     'Finance Analyst',         'E108', 'Mumbai',    '2024-06-03', 'confirmed', null),
  ('E110', 'Tara Singh',      'tara.singh@halcyon.example',      'tara.singh.intern@gmail.example','+91 82910 33478','KABPS1102D', 'Engineering', 'Engineering Intern',      'E105', 'Bengaluru', '2026-11-02', 'probation', '2027-02-01')
on conflict (employee_id) do update set
  full_name = excluded.full_name, work_email = excluded.work_email, personal_email = excluded.personal_email,
  phone = excluded.phone, pan = excluded.pan, department = excluded.department, designation = excluded.designation,
  manager_id = excluded.manager_id, location = excluded.location, joined_on = excluded.joined_on,
  employment_status = excluded.employment_status, probation_end = excluded.probation_end;

insert into leave_balances (employee_id, leave_type, entitled, used) values
  ('E101', 'casual', 12, 4), ('E101', 'sick', 10, 1), ('E101', 'earned', 21, 9),
  ('E102', 'casual', 12, 5), ('E102', 'sick', 10, 2), ('E102', 'earned', 14, 4),
  ('E103', 'casual', 12, 9), ('E103', 'sick', 10, 3), ('E103', 'earned', 10.5, 2),
  ('E104', 'casual', 12, 2), ('E104', 'sick', 10, 0), ('E104', 'earned', 8.75, 1),
  ('E105', 'casual', 12, 6), ('E105', 'sick', 10, 4), ('E105', 'earned', 21, 12),
  ('E106', 'casual', 12, 3), ('E106', 'sick', 10, 1), ('E106', 'earned', 21, 7),
  ('E107', 'casual', 12, 7), ('E107', 'sick', 10, 2), ('E107', 'earned', 21, 10),
  ('E108', 'casual', 12, 5), ('E108', 'sick', 10, 5), ('E108', 'earned', 21, 15),
  ('E109', 'casual', 12, 1), ('E109', 'sick', 10, 0), ('E109', 'earned', 12.25, 3),
  ('E110', 'casual', 4, 1), ('E110', 'sick', 4, 0), ('E110', 'earned', 1.75, 0)
on conflict (employee_id, leave_type) do update set entitled = excluded.entitled, used = excluded.used;

insert into assets (asset_tag, employee_id, kind, model, issued_on) values
  ('HX-1041', 'E101', 'laptop', 'MacBook Air M2 16GB', '2023-05-15'),
  ('HX-1188', 'E102', 'laptop', 'MacBook Air M2 16GB', '2024-02-01'),
  ('HX-1302', 'E103', 'laptop', 'ThinkPad T14 Gen 4',  '2024-08-12'),
  ('HX-1355', 'E104', 'laptop', 'MacBook Air M2 16GB', '2025-01-06'),
  ('HX-0870', 'E105', 'laptop', 'MacBook Pro 14 M3',   '2024-04-02'),
  ('HX-1402', 'E110', 'laptop', 'ThinkPad T14 Gen 4',  '2026-11-02'),
  ('HX-M2401','E102', 'monitor','Dell 24-inch USB-C',  '2024-02-01')
on conflict (asset_tag) do update set employee_id = excluded.employee_id, model = excluded.model;

insert into tickets (ticket_id, employee_id, category, priority, summary, status, created_at) values
  ('HD-4821', 'E102', 'Access and accounts', 'P3', 'VPN access request for the analytics staging cluster', 'resolved', now() - interval '9 days'),
  ('HD-4903', 'E103', 'Software', 'P3', 'Install licence for the data profiling tool', 'in_progress', now() - interval '3 days'),
  ('HD-4911', 'E101', 'Hardware', 'P2', 'External monitor flickers when docked', 'open', now() - interval '1 day'),
  ('HD-4915', 'E110', 'Access and accounts', 'P4', 'Email alias for the intern mailing list', 'open', now() - interval '6 hours')
on conflict (ticket_id) do nothing;
