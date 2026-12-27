# Copyright 2022 Canonical Ltd.
# See LICENSE file for licensing details.
import base64
import json
import logging
from pathlib import Path

import pytest
import yaml

try:
    import jubilant
except ImportError:
    import jubilant_backports as jubilant

from .helpers import (
    fetch_action_get_connection_info,
    fetch_action_sync_s3_credentials,
    get_application_data,
    get_certificate_from_file,
    get_relation_data,
    is_relation_broken,
    is_relation_joined,
)

logger = logging.getLogger(__name__)

S3_METADATA = yaml.safe_load(Path("./metadata.yaml").read_text())
S3_APP_NAME = S3_METADATA["name"]

APP_METADATA = yaml.safe_load(
    Path("./tests/integration/application-charm/metadata.yaml").read_text()
)
APPLICATION_APP_NAME = APP_METADATA["name"]

APPS = [S3_APP_NAME, APPLICATION_APP_NAME]
FIRST_RELATION = "first-s3-credentials"
SECOND_RELATION = "second-s3-credentials"


def test_build_and_deploy(juju: jubilant.Juju, charm: str, application_charm: str):
    """Build the charm and deploy 1 units for provider and requirer charm."""
    juju.deploy(charm, app=S3_APP_NAME, num_units=1)
    juju.deploy(application_charm, app=APPLICATION_APP_NAME, num_units=1)

    juju.wait(
        lambda status: (
            len(status.apps[S3_APP_NAME].units) == 1
            and len(status.apps[APPLICATION_APP_NAME].units) == 1
            and all(
                unit.workload_status.current == "blocked"
                for unit in status.apps[S3_APP_NAME].units.values()
            )
            and all(
                unit.workload_status.current == "waiting"
                for unit in status.apps[APPLICATION_APP_NAME].units.values()
            )
        ),
        error=jubilant.any_error,
        timeout=1000,
    )

    status = juju.status()
    assert len(status.apps[S3_APP_NAME].units) == 1
    for unit in status.apps[S3_APP_NAME].units.values():
        assert unit.workload_status.current == "blocked"

    assert len(status.apps[APPLICATION_APP_NAME].units) == 1


def test_sync_credential_action(juju: jubilant.Juju):
    """Tests the correct output of actions."""
    s3_integrator_unit = f"{S3_APP_NAME}/0"
    with pytest.raises(jubilant.TaskError):
        juju.run(s3_integrator_unit, "get-s3-credentials")

    access_key = "test-access-key"
    secret_key = "test-secret-key"

    action_result = fetch_action_sync_s3_credentials(
        juju, s3_integrator_unit, access_key=access_key, secret_key=secret_key
    )

    juju.wait(lambda status: jubilant.all_active(status, S3_APP_NAME))

    assert action_result["ok"] == "Credentials successfully updated."

    connection_info = fetch_action_get_connection_info(juju, s3_integrator_unit)
    assert connection_info["access-key"] == "************"
    assert connection_info["secret-key"] == "************"

    # checks for another update of of the credentials
    updated_secret_key = "new-test-secret-key"
    action_result = fetch_action_sync_s3_credentials(
        juju, s3_integrator_unit, access_key=access_key, secret_key=updated_secret_key
    )

    juju.wait(lambda status: jubilant.all_active(status, S3_APP_NAME))

    # check that secret key has been updated
    assert action_result["ok"] == "Credentials successfully updated."

    connection_info = fetch_action_get_connection_info(juju, s3_integrator_unit)
    assert connection_info["access-key"] == "************"
    assert connection_info["secret-key"] == "************"


def test_config_options(juju: jubilant.Juju):
    """Tests the correct handling of configuration parameters."""
    # test tls-ca-chain
    ca_chain = get_certificate_from_file("tests/ca_chain.pem")
    ca_chain_bytes = base64.b64encode(ca_chain.encode("utf-8"))
    configuration_parameters = {
        "tls-ca-chain": ca_chain_bytes.decode("utf-8"),
        "s3-api-version": "1.0",
        "storage-class": "cinder",
        "attributes": "a1:v1, a2:v2, a3:v3",
        "path": "/test/path_1/",
        "region": "us-east-2",
        "endpoint": "s3.amazonaws.com",
        "experimental-delete-older-than-days": "7",
    }
    # apply new configuration options
    juju.config(S3_APP_NAME, configuration_parameters)
    # wait for active status
    juju.wait(lambda status: jubilant.all_active(status, S3_APP_NAME))
    # test the returns
    s3_integrator_unit = f"{S3_APP_NAME}/0"
    task = juju.run(s3_integrator_unit, "get-s3-connection-info")
    configured_options = task.results
    # test the correctness of the configuration fields
    assert configured_options["storage-class"] == "cinder"
    assert configured_options["s3-api-version"] == "1.0"
    assert configured_options["delete-older-than-days"] == "7"
    assert len(json.loads(configured_options["attributes"])) == 3
    assert len(json.loads(configured_options["tls-ca-chain"])) == 2
    assert configured_options["region"] == "us-east-2"
    assert configured_options["path"] == "/test/path_1/"
    assert configured_options["endpoint"] == "s3.amazonaws.com"


def test_relation_creation(juju: jubilant.Juju):
    """Relate charms and wait for the expected changes in status."""
    juju.integrate(S3_APP_NAME, f"{APPLICATION_APP_NAME}:{FIRST_RELATION}")

    juju.wait(
        lambda status: (
            is_relation_joined(juju, FIRST_RELATION, FIRST_RELATION)
            and jubilant.all_active(status, *APPS)
        )
    )
    juju.wait(lambda status: jubilant.all_active(status, *APPS))
    # test the content of the relation data bag

    relation_data = get_relation_data(juju, APPLICATION_APP_NAME, FIRST_RELATION)
    application_data = get_application_data(juju, APPLICATION_APP_NAME, FIRST_RELATION)
    # check if the different parameters correspond to expected ones.
    relation_id = relation_data[0].get("relation-id")
    # check correctness for some fields
    assert "access-key" in application_data
    assert "secret-key" in application_data
    assert "bucket" in application_data
    assert application_data["bucket"] == f"relation-{relation_id}"
    assert application_data["access-key"] == "test-access-key"
    assert application_data["secret-key"] == "new-test-secret-key"
    assert application_data["storage-class"] == "cinder"
    assert application_data["s3-api-version"] == "1.0"
    assert application_data["delete-older-than-days"] == "7"
    assert len(json.loads(application_data["attributes"])) == 3
    assert len(json.loads(application_data["tls-ca-chain"])) == 2
    assert application_data["region"] == "us-east-2"
    assert application_data["path"] == "/test/path_1/"

    # update bucket name and check if the change is propagated in the relation databag
    new_bucket_name = "new-bucket-name"
    params = {"bucket": new_bucket_name}
    juju.config(S3_APP_NAME, params)
    # wait for active status
    juju.wait(lambda status: jubilant.all_active(status, S3_APP_NAME))
    application_data = get_application_data(juju, APPLICATION_APP_NAME, FIRST_RELATION)
    # check bucket name
    assert application_data["bucket"] == new_bucket_name

    # check that bucket name set in the requirer application is correct
    juju.integrate(S3_APP_NAME, f"{APPLICATION_APP_NAME}:{SECOND_RELATION}")
    # wait for relation joined
    juju.wait(
        lambda status: (
            is_relation_joined(juju, SECOND_RELATION, SECOND_RELATION)
            and jubilant.all_active(status, *APPS)
        )
    )

    # read data of the second relation
    application_data = get_application_data(juju, APPLICATION_APP_NAME, SECOND_RELATION)
    assert "access-key" in application_data
    assert "secret-key" in application_data
    assert "bucket" in application_data
    # check correctness of connection parameters in the relation databag
    assert application_data["bucket"] == new_bucket_name
    assert application_data["access-key"] == "test-access-key"
    assert application_data["secret-key"] == "new-test-secret-key"
    assert application_data["storage-class"] == "cinder"
    assert application_data["s3-api-version"] == "1.0"
    assert application_data["delete-older-than-days"] == "7"
    assert len(json.loads(application_data["attributes"])) == 3
    assert len(json.loads(application_data["tls-ca-chain"])) == 2
    assert application_data["region"] == "us-east-2"
    assert application_data["path"] == "/test/path_1/"


def test_relation_broken(juju: jubilant.Juju):
    """Remove relation and wait for the expected changes in status."""
    # Remove relations
    juju.remove_relation(S3_APP_NAME, f"{APPLICATION_APP_NAME}:{FIRST_RELATION}")
    juju.wait(lambda status: is_relation_broken(juju, FIRST_RELATION, FIRST_RELATION))
    juju.remove_relation(S3_APP_NAME, f"{APPLICATION_APP_NAME}:{SECOND_RELATION}")
    juju.wait(lambda status: is_relation_broken(juju, SECOND_RELATION, SECOND_RELATION))
    # test correct application status
    juju.wait(
        lambda status: (
            jubilant.all_active(status, S3_APP_NAME)
            and jubilant.all_waiting(status, APPLICATION_APP_NAME)
        ),
        error=jubilant.any_error,
    )
