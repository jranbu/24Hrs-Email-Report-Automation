import time
from config import Config
from scrapper_new import run_report_process
from mailer import send_report_email, send_failure_email


def job():
    print(f"[{time.strftime('%H:%M:%S')}] Starting the automated report process...")
    
    max_retries = 3
    retry_delay = 10  # seconds
    
    for attempt in range(1, max_retries + 1):
        try:
            print(f"\n{'='*60}")
            print(f"Attempt {attempt}/{max_retries}")
            print(f"{'='*60}")
            report_path, sla_value = run_report_process(Config)

            if sla_value is None:
                print("❌ Unable to determine SLA value, aborting email flow.")
                return

            if sla_value >= Config.SLA_THRESHOLD:
                print(f"✅ SLA is acceptable ({sla_value}%), sending report email.")
                print(f"📍 Screenshot saved at: {report_path}")
                send_report_email(Config, report_path, sla_value)
                return

            print(f"⚠️ SLA below threshold ({sla_value}%), sending daily DP SLA report email immediately.")
            send_failure_email(Config, sla_value, report_path)
            return

        except Exception as e:
            print(f"❌ Attempt {attempt} failed: {e}")
            
            if attempt < max_retries:
                print(f"⏳ Retrying in {retry_delay} seconds... (Attempt {attempt + 1} of {max_retries})")
                time.sleep(retry_delay)
            else:
                print(f"❌ All {max_retries} attempts failed. Automation aborted.")
                raise


if __name__ == "__main__":
    job()