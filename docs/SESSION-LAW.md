# SESSION LAW (2026-12-25، فرمان مالک)
- تعداد اکانتها محدود؛ سوختن سشن = از دست دادن اکانت. هیچ write تأییدنشده روی سشن زنده.
- لاگین مجدد بدون OTP: complete_password_auth {password, phoneNumber} + DeviceId ثابت per-اکانت.
- سشنها: /root/persianclub/ch-sessions.json (chmod 600)؛ نگهبان: session-guard.py هر 45min.
- مرگ سشن = توقف فوری همهٔ کارها + گزارش تلگرام به مالک.
