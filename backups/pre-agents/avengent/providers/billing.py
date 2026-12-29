"""Verify key ownership and billing via authenticated Google APIs."""

import json
import logging
import os
import re

from avengent.domain import Pause


async def billing_check(session, key, credentials):
    def check_status(response, stage):
        if response.status != 200:
            logging.warning(
                json.dumps(dict(event="billing_preflight_failed", stage=stage, http=response.status))
            )
            raise Pause("BILLING_UNVERIFIED")

    if credentials["type"] != "authorized_user":
        raise Pause("BILLING_UNVERIFIED")
    data = {k: credentials[k] for k in ("client_id", "client_secret", "refresh_token")}
    async with session.post(
        "https://oauth2.googleapis.com/token",
        allow_redirects=False,
        data=dict(data, grant_type="refresh_token"),
    ) as response:
        check_status(response, "oauth")
        token = (await response.json())["access_token"]
    headers = {"Authorization": "Bearer " + token}
    if credentials.get("quota_project_id"):
        headers["x-goog-user-project"] = credentials["quota_project_id"]
    async with session.get(
        "https://apikeys.googleapis.com/v2/keys:lookupKey",
        params={"keyString": key},
        headers=headers,
        allow_redirects=False,
    ) as response:
        check_status(response, "lookup")
        lookup = await response.json()
        parent = re.fullmatch(r"(projects/[0-9]+)(?:/locations/global)?", lookup.get("parent", ""))
        if not parent:
            raise Pause("BILLING_UNVERIFIED")
        project = parent[1]
        if not re.fullmatch(project + r"/locations/global/keys/[A-Za-z0-9_-]+", lookup.get("name", "")):
            raise Pause("BILLING_UNVERIFIED")
    async with session.get(
        f"https://cloudbilling.googleapis.com/v1/{project}/billingInfo",
        headers=headers,
        allow_redirects=False,
    ) as response:
        check_status(response, "billing_info")
        info = await response.json()
        # A closed account can still be linked even when billingEnabled is false.
        account = info.get("billingAccountName", "")
        if info.get("billingEnabled") is True or account:
            raise Pause("BILLING_BLOCKED")
        if info.get("billingEnabled") is not False or account != "":
            raise Pause("BILLING_UNVERIFIED")
        # Google can canonicalize a numeric project number to its project ID.
        project_id = info.get("projectId")
        if (
            not isinstance(project_id, str)
            or not project_id
            or info.get("name") != f"projects/{project_id}/billingInfo"
        ):
            raise Pause("BILLING_UNVERIFIED")
        expected = os.environ.get("AVENGENT_PROJECT_ID")
        if expected is not None and expected != project_id:
            raise Pause("BILLING_UNVERIFIED")
