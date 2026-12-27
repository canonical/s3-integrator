# Copyright 2022 Canonical Ltd.
# See LICENSE file for licensing details.
import json
import logging
from typing import Dict, Optional

try:
    import jubilant
except ImportError:
    import jubilant_backports as jubilant

logger = logging.getLogger(__name__)


def fetch_action_get_credentials(juju: jubilant.Juju, unit: str) -> Dict:
    """Helper to run an action to fetch credentials.

    Args:
        juju: The jubilant Juju instance
        unit: The unit on which to run the get-s3-credentials action for credentials
    Returns:
        A dictionary with the server config username and password
    """
    task = juju.run(unit, "get-s3-credentials")
    return task.results


def fetch_action_get_connection_info(juju: jubilant.Juju, unit: str) -> Dict:
    """Helper to run an action to fetch connection info.

    Args:
        juju: The jubilant Juju instance
        unit: The unit on which to run the get-s3-connection-info action for credentials
    Returns:
        A dictionary with the server config username and password
    """
    task = juju.run(unit, "get-s3-connection-info")
    return task.results


def fetch_action_sync_s3_credentials(
    juju: jubilant.Juju, unit: str, access_key: str, secret_key: str
) -> Dict:
    """Helper to run an action to sync credentials.

    Args:
        juju: The jubilant Juju instance
        unit: The unit on which to run the sync-s3-credentials action
        access_key: the access_key to access the s3 compatible endpoint
        secret_key: the secret key to access the s3 compatible endpoint
    Returns:
        A dictionary with the server config username and password
    """
    parameters = {"access-key": access_key, "secret-key": secret_key}
    task = juju.run(unit, "sync-s3-credentials", params=parameters)
    return task.results


def is_relation_joined(juju: jubilant.Juju, endpoint_one: str, endpoint_two: str) -> bool:
    """Check if a relation is joined.

    Args:
        juju: The jubilant Juju instance
        endpoint_one: The first endpoint of the relation
        endpoint_two: The second endpoint of the relation
    """
    status = juju.status()
    for app in status.apps.values():
        if endpoint_one in app.relations or endpoint_two in app.relations:
            return True
    return False


def is_relation_broken(juju: jubilant.Juju, endpoint_one: str, endpoint_two: str) -> bool:
    """Check if a relation is broken.

    Args:
        juju: The jubilant Juju instance
        endpoint_one: The first endpoint of the relation
        endpoint_two: The second endpoint of the relation
    """
    status = juju.status()
    for app in status.apps.values():
        if endpoint_one in app.relations or endpoint_two in app.relations:
            return False
    return True


def run_command_on_unit(juju: jubilant.Juju, unit: str, command: str) -> Optional[str]:
    """Run a command in one Juju unit.

    Args:
        juju: The jubilant Juju instance
        unit: the Juju unit instance.
        command: the command to run.

    Returns:
        command execution output or none if the command produces no output.
    """
    task = juju.exec(command, unit=unit)
    assert task.return_code == 0, (
        f"{command} failed ({task.return_code}): {task.stderr or task.stdout}"
    )
    return task.stdout


def get_relation_data(
    juju: jubilant.Juju,
    application_name: str,
    relation_name: str,
) -> list:
    """Returns a list that contains the relation-data.

    Args:
        juju: The jubilant Juju instance
        application_name: The name of the application
        relation_name: name of the relation to get connection data from
    Returns:
        a list that contains the relation-data
    """
    status = juju.status()
    units_ids = [
        unit_name.split("/")[1] for unit_name in status.apps[application_name].units.keys()
    ]
    assert len(units_ids) > 0
    unit_name = f"{application_name}/{units_ids[0]}"
    # Use juju.cli directly since show_unit is not available in jubilant-backports.
    stdout = juju.cli("show-unit", unit_name, "--format=json")
    unit_info = json.loads(stdout)
    if unit_name not in unit_info:
        raise ValueError(f"no unit info could be grabbed for {unit_name}")
    unit_data = unit_info[unit_name]
    relation_info = unit_data.get("relation-info", [])
    if not relation_info:
        raise ValueError(f"no unit info could be grabbed for {unit_name}")
    # Filter the data based on the relation name.
    relation_data = [v for v in relation_info if v.get("endpoint") == relation_name]
    if len(relation_data) == 0:
        raise ValueError(
            f"no relation data could be grabbed on relation with endpoint {relation_name}"
        )

    return relation_data


def get_application_data(
    juju: jubilant.Juju,
    application_name: str,
    relation_name: str,
) -> Dict:
    """Returns the application data bag of a given application and relation.

    Args:
        juju: The jubilant Juju instance
        application_name: The name of the application
        relation_name: name of the relation to get connection data from
    Returns:
        a dictionary that contains the application-data
    """
    relation_data = get_relation_data(juju, application_name, relation_name)
    application_data = relation_data[0].get("application-data", {})
    return application_data


def get_certificate_from_file(filename: str) -> str:
    """Returns the certificate as a string."""
    with open(filename, "r") as file:
        certificate = file.read()
    return certificate
