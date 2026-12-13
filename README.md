# MAMS

نسخة من كود نظام إدارة الأصول الإعلامية. تشغيلها على جهاز جديد يبدأ بمكتبة وحسابات جديدة.

## تشغيل محلي على جهاز جديد

ثبّت Python 3.12 وDocker مع Compose، ثم نفّذ من مجلد المشروع في PowerShell.

```powershell
python infrastructure/setup_env.py
docker compose -p mams-clean-dev --env-file .env -f infrastructure/compose.yaml up --build -d
docker compose -p mams-clean-dev --env-file .env -f infrastructure/compose.yaml exec backend python manage.py createsuperuser
```

افتح <http://localhost:5173> وسجّل بالحساب اللي أنشأته. شوف [إعداد التطوير](DEVELOPMENT_SETUP.md) للتفاصيل و[دليل شبكة الشركة](docs/LAN_DEPLOYMENT.md) للنشر.

النسخة لا تتضمن أرشيف الصور أو الفيديوهات أو قاعدة بيانات أو إعدادات تشغيل فعلية. ملف الشعار الأصلي استُبدل بعلامة M. رسومات SVG الموجودة جزء من واجهة تسجيل الدخول.
