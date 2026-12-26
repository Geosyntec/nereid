import json

import networkx as nx
import pytest

from nereid.models import network_models
from nereid.src.network.utils import clean_graph_dict
from nereid.tests.utils import get_test_data, poll_testclient_url


@pytest.mark.parametrize(
    "post_response_name, isfast, isvalid",
    [
        ("valid_graph_response_fast", True, True),
        ("invalid_graph_response_fast", True, False),
        ("valid_graph_response_slow", False, True),
        ("invalid_graph_response_slow", False, False),
    ],
)
def test_post_network_validate(
    client, named_validation_responses, post_response_name, isfast, isvalid
):
    post_response = named_validation_responses[post_response_name]
    prjson = post_response.json()
    assert network_models.NetworkValidationResponse(**prjson)
    assert prjson["status"].lower() != "failure"

    if prjson.get("result_route"):
        prjson = poll_testclient_url(client, prjson["result_route"]).json()
    assert prjson["status"].lower() == "success"
    assert prjson["data"] is not None
    assert prjson["data"]["isvalid"] == isvalid


@pytest.mark.parametrize(
    "post_response_name, isfast, isvalid",
    [
        ("valid_graph_response_fast", True, True),
        ("invalid_graph_response_fast", True, False),
        ("valid_graph_response_slow", False, True),
        ("invalid_graph_response_slow", False, False),
    ],
)
def test_get_network_validate(
    client, named_validation_responses, post_response_name, isfast, isvalid
):
    post_response = named_validation_responses[post_response_name]

    prjson = post_response.json()
    grjson = prjson
    result_route = prjson.get("result_route")

    if result_route:
        get_route = f"api/v1/task/{prjson.get('task_id', 'error$!#*&^')}"
        get_response = client.get(get_route)
        assert get_response.status_code == 200, (prjson, get_route)

        get_response = client.get(result_route)
        assert get_response.status_code == 200

        grjson = get_response.json()
    assert network_models.NetworkValidationResponse(**grjson)

    assert grjson["task_id"] == prjson["task_id"]
    assert grjson["result_route"] == prjson["result_route"]
    if isfast:
        assert grjson["status"].lower() == "success"
        assert grjson["data"] is not None
        assert grjson["data"]["isvalid"] == isvalid
    else:
        assert grjson["status"].lower() != "failure"


@pytest.mark.parametrize(
    "post_response_name, exp",
    [
        (
            "subgraph_response_fast",
            {
                "subgraph_nodes": [
                    {
                        "nodes": [
                            {"id": "3", "metadata": {}},
                            {"id": "7", "metadata": {}},
                            {"id": "5", "metadata": {}},
                            {"id": "29", "metadata": {}},
                            {"id": "23", "metadata": {}},
                            {"id": "17", "metadata": {}},
                            {"id": "9", "metadata": {}},
                            {"id": "13", "metadata": {}},
                            {"id": "1", "metadata": {}},
                            {"id": "11", "metadata": {}},
                        ]
                    },
                    {
                        "nodes": [
                            {"id": "12", "metadata": {}},
                            {"id": "6", "metadata": {}},
                            {"id": "2", "metadata": {}},
                            {"id": "4", "metadata": {}},
                            {"id": "24", "metadata": {}},
                            {"id": "10", "metadata": {}},
                            {"id": "16", "metadata": {}},
                            {"id": "18", "metadata": {}},
                            {"id": "14", "metadata": {}},
                        ]
                    },
                ]
            },
        )
    ],
)
def test_get_finished_network_subgraph(
    client, named_subgraph_responses, post_response_name, exp
):
    post_response = named_subgraph_responses[post_response_name]

    prjson = post_response.json()
    grjson = prjson
    result_route = prjson.get("result_route")

    if result_route:
        get_response = poll_testclient_url(client, result_route)
        assert get_response.status_code == 200

        grjson = get_response.json()
        assert grjson["task_id"] is not None
        assert grjson["result_route"] is not None
    assert network_models.SubgraphResponse(**prjson)

    assert grjson["status"].lower() == "success"
    assert grjson["data"] is not None

    assert len(grjson["data"]["subgraph_nodes"]) == len(exp["subgraph_nodes"])


@pytest.mark.parametrize(
    "post_response_name", [("subgraph_response_fast"), ("subgraph_response_slow")]
)
def test_post_network_subgraph(client, named_subgraph_responses, post_response_name):
    post_response = named_subgraph_responses[post_response_name]
    assert post_response.status_code == 200
    prjson = post_response.json()
    assert network_models.SubgraphResponse(**prjson)
    assert prjson["status"].lower() != "failure"


@pytest.mark.parametrize("post_response_name", ["subgraph_response_fast"])
def test_get_render_subgraph_svg_fast(
    client, named_subgraph_responses, post_response_name
):
    post_response = named_subgraph_responses[post_response_name]
    assert post_response.status_code == 200
    rjson = post_response.json()

    result_route = rjson.get("result_route")

    if result_route:
        svg_response = poll_testclient_url(client, result_route + "/img")
        assert svg_response.status_code == 200
        assert "DOCTYPE svg PUBLIC" in svg_response.content.decode()

        # try to cover cached retrieval by asking again
        svg_response = client.get(result_route + "/img")
        assert svg_response.status_code == 200


@pytest.mark.parametrize("timeout", [0.000001, 5.0])
def test_get_render_subgraph_svg_slow(client, timeout):
    slow_graph = clean_graph_dict(nx.gn_graph(300, kernel=lambda x: 1, seed=42))
    nodes = [{"id": "3"}, {"id": "29"}, {"id": "18"}]

    payload = {"graph": slow_graph, "nodes": nodes}

    # test async
    route = "api/v1/network/subgraph"
    response = client.post(route, json=payload)
    result_route = response.json().get("result_route")
    q = f"?timeout={timeout:0.9f}" if timeout else ""
    if result_route:
        svg_response = client.get(result_route + "/img" + q)
        if "html" not in svg_response.headers["content-type"]:  # pragma: no branch
            srjson = response.json()
            assert srjson["status"].lower() != "failure"
            assert srjson["task_id"] is not None
            svg_response = poll_testclient_url(client, result_route + "/img" + q)

        assert "DOCTYPE svg PUBLIC" in svg_response.content.decode()
        svg_response = client.get(result_route + "/img")
        assert svg_response.status_code == 200
    else:
        # test sync
        route += "/img"
        response = client.post(route, json=payload)
        assert response.status_code == 200, response


@pytest.mark.parametrize(
    "post_response_name", ["subgraph_response_fast", "subgraph_response_slow"]
)
def test_get_render_subgraph_svg_bad_media_type(
    client,
    named_subgraph_responses,
    post_response_name,
):
    post_response = named_subgraph_responses[post_response_name]
    assert post_response.status_code == 200
    rjson = post_response.json()

    result_route = rjson.get("result_route")
    if result_route:
        svg_response = client.get(result_route + "/img?media_type=png")
        assert svg_response.status_code == 400
        assert "media_type not supported" in svg_response.content.decode()


@pytest.mark.parametrize("min_branch_size", [2, 6, 10, 50])
@pytest.mark.parametrize("n_graphs", [1, 3, 5, 10])
@pytest.mark.parametrize("min_max", [(10, 11), (20, 40)])
def test_post_solution_sequence(
    solution_sequence_response, min_branch_size, n_graphs, min_max
):
    key = min_branch_size, n_graphs, min_max
    post_response = solution_sequence_response[key]

    assert post_response.status_code == 200, post_response.content
    prjson = post_response.json()
    assert network_models.SolutionSequenceResponse(**prjson)
    assert prjson["status"].lower() != "failure"


@pytest.mark.parametrize("min_branch_size", [2, 6, 10, 50])
@pytest.mark.parametrize("n_graphs", [1, 3, 5, 10])
@pytest.mark.parametrize("min_max", [(10, 11), (20, 40)])
def test_get_solution_sequence(
    client, solution_sequence_response, min_branch_size, n_graphs, min_max
):
    key = min_branch_size, n_graphs, min_max
    post_response = solution_sequence_response[key]

    prjson = post_response.json()
    grjson = prjson
    result_route = prjson.get("result_route")
    if result_route:
        get_response = poll_testclient_url(client, result_route)
        assert get_response.status_code == 200

        grjson = get_response.json()
        assert grjson["task_id"] == prjson["task_id"]
        assert grjson["result_route"] == prjson["result_route"]
    assert network_models.SolutionSequenceResponse(**prjson)
    assert grjson["status"].lower() == "success"
    assert grjson["data"] is not None


@pytest.mark.parametrize("min_branch_size", [6])
@pytest.mark.parametrize("n_graphs", [1, 3])
@pytest.mark.parametrize("min_max", [(3, 4), (10, 11), (20, 40)])
@pytest.mark.parametrize("timeout", [0.000001, 5.0])
def test_get_render_solution_sequence(
    client,
    solution_sequence_response,
    min_branch_size,
    n_graphs,
    min_max,
    timeout,
):
    key = min_branch_size, n_graphs, min_max
    post_response = solution_sequence_response[key]
    assert post_response.status_code == 200

    prjson = post_response.json()
    result_route = prjson.get("result_route")

    if result_route:
        q = f"?timeout={timeout:0.9f}" if timeout else ""
        response = client.get(result_route + "/img" + q)
        assert response.status_code == 200, response

        if "html" not in response.headers["content-type"]:  # pragma: no branch
            srjson = response.json()
            assert srjson["status"].lower() != "failure", srjson
            assert srjson["task_id"] is not None
            response = poll_testclient_url(client, result_route + "/img" + q)

        assert "DOCTYPE svg PUBLIC" in response.content.decode()

        response = client.get(result_route + "/img")
        assert response.status_code == 200


@pytest.mark.parametrize("route", ["subgraph", "solution_sequence"])
def test_get_image_of_a_task_that_is_not_done(client, async_mode, route):
    """An unknown task id is always pending, so this does not depend on timing."""
    if async_mode:
        response = client.get(f"api/v1/network/{route}/not-a-task/img")

        assert response.status_code == 200, response.content
        srjson = response.json()
        assert srjson["task_id"] == "not-a-task"
        assert srjson["status"] == "PENDING"
        assert srjson["data"] is None


def test_get_render_solution_sequence_bad_media_type(
    client, solution_sequence_response
):
    key = 6, 3, (10, 11)
    post_response = solution_sequence_response[key]
    assert post_response.status_code == 200

    prjson = post_response.json()
    result_route = prjson.get("result_route")
    if result_route:
        svg_response = client.get(result_route + "/img?media_type=png")
        assert svg_response.status_code == 400
        assert "media_type not supported" in svg_response.content.decode()


def test_post_solution_sequence_rejects_invalid_graph(client):
    graph = json.loads(get_test_data("network_validate_is_invalid_cycle.json"))

    response = client.post("api/v1/network/solution_sequence", json=graph)

    assert response.status_code == 422, response.content
    assert "node_cycles" in response.text
