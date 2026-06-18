import mimetypes
import os
import smtplib
from email.message import EmailMessage
from datetime import datetime

def _attach_inline_image(msg, image_path, cid_name):
    if not image_path or not os.path.isfile(image_path):
        return False
    guessed_type = mimetypes.guess_type(image_path)[0]
    maintype, subtype = guessed_type.split('/') if guessed_type else ('image', 'png')
    with open(image_path, 'rb') as img:
        img_data = img.read()
    msg.get_payload()[1].add_related(
        img_data,
        maintype=maintype,
        subtype=subtype,
        cid=f"<{cid_name}>"
    )
    return True

def _attach_file(msg, file_path, content_type=None):
    try:
        with open(file_path, 'rb') as f:
            file_data = f.read()
            file_name = os.path.basename(file_path)
        if content_type:
            maintype, subtype = content_type.split('/')
        else:
            guessed = mimetypes.guess_type(file_path)[0] or 'application/octet-stream'
            maintype, subtype = guessed.split('/')
        msg.add_attachment(
            file_data,
            maintype=maintype,
            subtype=subtype,
            filename=file_name
        )
        return True
    except Exception:
        return False

def _build_sla_email_content(config, sla_value):
    date_display = datetime.now().strftime('%d-%m-%Y')
    logo_cid = 'cuculus_logo'
    subject = f"Daily DP SLA Report: {date_display}"

    if sla_value is None or sla_value >= config.SLA_THRESHOLD:
        body_message = (
            "Please find the SLA report for today’s Daily Profile attached. The SLA target has been achieved for today."
        )
    elif sla_value < 20:
        body_message = (
            "We are currently not receiving data for the Daily Load Profile today. This may be due to an issue on the Vivogrid side or the HES side. "
            "Our respective teams are investigating the issue and will work to resolve it as soon as possible."
        )
    else:
        body_message = (
            "We are unable to achieve the SLA because most of the devices are offline. Please find the SLA report for today’s Daily Profile attached."
        )

    text_content = (
        f"Hi Team,\n\n"
        f"{body_message}\n\n"
        f"This is an automated notification from the Cuculus Reporting system.\n\n"
        f"Regards,\n"
        f"reportbot@CCI\n"
        f"https://www.cuculus.com/"
    )

    html_content = (
        f"<html><body style='font-family:Calibri, serif; color:#1a1a1a; line-height:1.5; margin:0; padding:0; font-size:16px; font-weight:normal;'>"
        f"<div style='position:relative; max-width:680px; width:100%; margin:0; padding:40px; background-color:rgba(255,255,255,0.95); text-align:left;'>"
        f"<p style='margin:0 0 16px 0;'>Hi Team,</p>"
        f"<p style='margin:0 0 16px 0;'>{body_message}</p>"
        f"<p style='margin:0 0 16px 0;'>This is an automated notification from the Cuculus Reporting system.</p>"
        f"<p style='font-size:16px; font-weight:400; margin:18px 0 0 0;'>Best regards,<br />reportbot@CCI<br />Internet: <a href='https://www.cuculus.com/' style='color:#1a73e8; text-decoration:none;'>https://www.cuculus.com/</a></p>"
        f"<div style='text-align:left; margin-top:20px;'>"
        f"<a href='https://www.cuculus.com/' target='_blank' style='display:inline-block;'>"
        f"<img src=\"cid:{logo_cid}\" alt=\"Cuculus Logo\" style=\"width:700px; max-width:100%; height:auto; display:left-corner; border:none;\"/>"
        f"</a>"
        f"</div>"
        f"<p style='font-size:14px; font-weight:400; margin:18px 0 0 0; color:#4a4a4a;'>Headquarters: Cuculus GmbH | Lindenstraße 9-11 | 98693 Ilmenau, Germany </p>"
        f"<p style='font-size:14px; font-weight:400; margin:0px 0 0 0; color:#4a4a4a;'>Locations: Leipzig, Germany | Erfurt, Germany | Johannesburg, South Africa | Dubai, United Arab Emirates | Bengaluru, India</p>"
        f"</div></body></html>"
    )

    return subject, text_content, html_content


def send_report_email(config, image_path, sla_value):
    """
    Sends the Daily DP SLA report email with the appropriate body based on SLA value.
    """
    msg = EmailMessage()
    subject, text_content, html_content = _build_sla_email_content(config, sla_value)
    msg['Subject'] = subject
    msg['From'] = config.SENDER
    msg['To'] = config.RECEIVER
    msg['Cc'] = ", ".join(config.CC)
    msg.set_content(text_content)
    msg.add_alternative(html_content, subtype='html')

    logo_cid = 'cuculus_logo'
    logo_path = os.path.join(os.path.dirname(__file__), 'CCI signature 1 HQ.png')
    _attach_inline_image(msg, logo_path, logo_cid)

    if image_path:
        with open(image_path, "rb") as f:
            file_data = f.read()
        file_name = os.path.basename(image_path)
        msg.add_attachment(
            file_data,
            maintype="image",
            subtype="png",
            filename=file_name
        )
        print(f"Screenshot attached: {file_name}")

    try:
        with smtplib.SMTP(config.SMTP_SERVER, config.SMTP_PORT) as smtp:
            smtp.starttls()
            smtp.login(config.SENDER, config.SENDER_PASS)
            smtp.send_message(msg)
        print("✅ Email sent successfully!")
    except Exception as e:
        print(f"❌ Failed to send email: {e}")


def send_failure_email(config, sla_value, image_path=None):
    return send_report_email(config, image_path, sla_value)
 