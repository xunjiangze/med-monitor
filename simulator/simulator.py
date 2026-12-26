"""使用虚构患者数据上报体征。运行示例：python simulator/simulator.py --once"""
import argparse
import math
import os
import random
import sys
import time
from datetime import datetime

import requests


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="模拟设备向智慧医疗系统上报五项体征")
    parser.add_argument("--base-url", default="http://127.0.0.1:5000", help="服务地址")
    parser.add_argument("--interval", type=float, default=3, help="上报间隔秒数，默认 3")
    parser.add_argument("--token", default=os.getenv("MEDICAL_DEVICE_TOKEN", "med-sim-2026"))
    parser.add_argument("--staff-user", default="nurse01")
    parser.add_argument("--staff-pass", default="Nurse@12345")
    parser.add_argument("--once", action="store_true", help="只上报一次")
    parser.add_argument("--abnormal-ratio", type=float, default=0.15,
                        help="每项独立生成偏离值的概率，默认 0.15")
    args = parser.parse_args(argv)
    if not math.isfinite(args.interval) or args.interval < 0.5:
        parser.error("--interval 必须至少为 0.5 秒")
    if not 0 <= args.abnormal_ratio <= 1:
        parser.error("--abnormal-ratio 必须在 0 和 1 之间")
    args.base_url = args.base_url.rstrip("/")
    return args


def generate_sample(patient_id, ratio):
    def draw(normal, *unusual):
        bounds = random.choice(unusual) if random.random() < ratio else normal
        return random.randint(*bounds)

    return {
        "patient_id": patient_id,
        "heart_rate": draw((65, 95), (45, 58), (115, 140)),
        "systolic": draw((110, 140), (165, 185)),
        "diastolic": draw((65, 88), (95, 110)),
        "spo2": draw((95, 99), (88, 93)),
        "temperature": draw((362, 372), (376, 390)) / 10,
    }


class ApiFailure(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(f"{code} {message}")


def response_data(response):
    try:
        body = response.json()
    except ValueError:
        raise ApiFailure(response.status_code, "服务未返回 JSON") from None
    if not isinstance(body, dict) or "code" not in body or "data" not in body:
        raise ApiFailure(response.status_code, "响应格式错误")
    if response.status_code != 200 or body["code"] != 0:
        raise ApiFailure(body["code"], body.get("message", "请求失败"))
    return body["data"]


def fetch_patients(args):
    # 医护登录态只用于查询患者，设备上报单独使用令牌。
    with requests.Session() as staff:
        response_data(staff.post(
            args.base_url + "/api/auth/login",
            json={"username": args.staff_user, "password": args.staff_pass},
            timeout=10, allow_redirects=False,
        ))
        data = response_data(staff.get(
            args.base_url + "/api/patients", params={"page": 1, "page_size": 100},
            timeout=10, allow_redirects=False,
        ))
    return data["items"]


def report_once(device, args, patient):
    sample = generate_sample(patient["id"], args.abnormal_ratio)
    result = response_data(device.post(
        args.base_url + "/api/vitals/report", json=sample,
        headers={"X-Device-Token": args.token}, timeout=10, allow_redirects=False,
    ))
    print(
        f"[{datetime.now():%H:%M:%S}] patient={patient['id']}({patient['name']}) "
        f"HR={sample['heart_rate']} BP={sample['systolic']}/{sample['diastolic']} "
        f"SpO2={sample['spo2']} T={sample['temperature']:.1f} "
        f"-> vital_id={result['vital_id']} alerts={result['alerts_created']}",
        flush=True,
    )


def main(argv=None):
    args = parse_args(argv)
    patients = None
    with requests.Session() as device:
        while True:
            try:
                if patients is None:
                    patients = fetch_patients(args)
                    if not patients:
                        print("患者列表为空，请先添加虚构患者。", file=sys.stderr)
                        return 1
                report_once(device, args, random.choice(patients))
                if args.once:
                    return 0
            except ApiFailure as exc:
                print(f"请求失败：{exc}", file=sys.stderr)
                if args.once or patients is None:
                    return 1
                if exc.code == 1004:
                    patients = None  # 患者可能已删除，下一轮刷新列表。
            except requests.RequestException as exc:
                print(f"网络请求异常：{type(exc).__name__}", file=sys.stderr)
                if args.once:
                    return 1
            time.sleep(args.interval)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n模拟器已停止。")
