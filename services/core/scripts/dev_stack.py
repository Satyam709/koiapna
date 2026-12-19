"""Fill a deployed stack with the fixture seed and one test login per role.

``make -C services/core seed STAGE=dev``. Safe to repeat: existing records are
left alone, so it never resets a ledger that is already in use.

Logins are ``desk@``, ``shelter@``, ``collection@`` and ``vol_01@``..``vol_06@example.com``.
They share one random password, kept in SSM at ``/garmahat/<stage>/test-user-password``.
"""

from __future__ import annotations

import argparse
import os
import re
import secrets
from datetime import timedelta
from typing import Any

import boto3
from garmahat_contracts import fixtures

from garmahat_core import clock
from garmahat_core.db import ConditionFailed, Repo

USERS: dict[str, tuple[str, dict[str, str]]] = {
    "desk": ("coordinator", {"org_id": "org_01"}),
    "shelter": ("org", {"org_id": "org_02"}),
    "collection": ("org", {"org_id": "org_01"}),
    **{f"vol_0{i}": ("volunteer", {"volunteer_id": f"vol_0{i}"}) for i in range(1, 7)},
}


def outputs(stage: str, region: str) -> dict[str, str]:
    stacks = boto3.client("cloudformation", region_name=region).describe_stacks(StackName=f"garmahat-shared-{stage}")
    return {o["OutputKey"]: o["OutputValue"] for o in stacks["Stacks"][0]["Outputs"]}


def use_stack(out: dict[str, str], region: str) -> None:
    """``SitesTable`` -> ``TABLE_SITES``, as in template.yaml."""
    os.environ["AWS_REGION"] = region
    for key, value in out.items():
        if key.endswith("Table"):
            os.environ["TABLE_" + re.sub(r"(?<!^)(?=[A-Z])", "_", key.removesuffix("Table")).upper()] = value


def seed(repo: Repo) -> tuple[int, int]:
    now = clock.now()
    records: list[Any] = [
        record
        for name in ("orgs.json", "sites.json", "volunteers.json", "stock.json")
        for record in fixtures.validate(name)
    ]
    added = 0
    for record in records:
        if hasattr(record, "location_updated_at"):
            record = record.model_copy(update={"location_updated_at": now - timedelta(minutes=1)})
        try:
            repo.put(record, condition="new")
            added += 1
        except ConditionFailed:
            pass
    return added, len(records)


def test_password(stage: str, region: str) -> str:
    ssm = boto3.client("ssm", region_name=region)
    name = f"/garmahat/{stage}/test-user-password"
    try:
        return str(ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"])
    except ssm.exceptions.ParameterNotFound:
        password = f"{secrets.token_urlsafe(18)}a1"
        ssm.put_parameter(Name=name, Value=password, Type="SecureString")
        return password


def create_users(pool: str, password: str, region: str) -> None:
    idp = boto3.client("cognito-idp", region_name=region)
    for name, (group, claims) in USERS.items():
        email = f"{name}@example.com"
        attributes = [{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}]
        attributes += [{"Name": f"custom:{k}", "Value": v} for k, v in claims.items()]
        try:
            idp.admin_create_user(UserPoolId=pool, Username=email, UserAttributes=attributes, MessageAction="SUPPRESS")
        except idp.exceptions.UsernameExistsException:
            idp.admin_update_user_attributes(UserPoolId=pool, Username=email, UserAttributes=attributes)
        idp.admin_set_user_password(UserPoolId=pool, Username=email, Password=password, Permanent=True)
        idp.admin_add_user_to_group(UserPoolId=pool, Username=email, GroupName=group)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--stage", default="dev")
    parser.add_argument("--region", default="ap-southeast-2")
    args = parser.parse_args()
    out = outputs(args.stage, args.region)
    use_stack(out, args.region)
    added, total = seed(Repo())
    print(f"seed: {added} added, {total - added} already there")
    create_users(out["UserPoolId"], test_password(args.stage, args.region), args.region)
    print(f"logins: {len(USERS)} ready; password in SSM /garmahat/{args.stage}/test-user-password")


if __name__ == "__main__":
    main()
