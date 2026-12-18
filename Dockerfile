FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY static ./static
# מסד הנתונים נשמר בתיקייה הזו — בענן יש לחבר אליה דיסק קבוע (Disk / Volume)
ENV DATABASE_PATH=/app/data/flights.db
RUN mkdir -p /app/data
EXPOSE 8000
# שירותי ענן מעבירים את הפורט במשתנה PORT
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
