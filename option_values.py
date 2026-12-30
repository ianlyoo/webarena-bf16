"""Post hoc audit of dropdown values that match no option label in the observation."""

from bs4 import BeautifulSoup
from show_step import transition


def dropdown(state, element):
    nodes = BeautifulSoup(state["html"], "html.parser").find_all(id=element)
    if len(nodes) != 1 or nodes[0].name != "select":
        return None, ()
    node, = nodes
    choices = tuple(
        (o.get("value"), o.get_text().strip(" \n")) for o in node.find_all("option")
    )
    return node.get("data-value"), choices


def value_only(group, arm, seed):
    """Compare the observations on either side of an accepted selection command."""
    from study import create_webrl_id_based_action

    for task, episode in sorted(group.items()):
        for j, step in enumerate(episode["steps"], 1):
            if step["action"] != "SELECT_DROPDOWN_OPTION" or step.get("execution_error"):
                continue
            command = create_webrl_id_based_action(step["command"])
            argument = command["argument"]
            before, options = dropdown(step["state"], step["element"])
            labels = [text for value, text in options if value == argument]
            if len(labels) != 1 or any(argument.lower() in text.lower() for _, text in options):
                continue
            after = transition(episode, j)["after"]
            current, following = dropdown(after, step["element"])
            comparable = (
                step["state"]["url"] == after["url"] and options == following
                and before is not None and current is not None
            )
            yield dict(
                lite_id=task, arm=arm, seed=seed, decision=j, credit=episode["score"],
                element=step["element"], argument=argument, option_label=labels[0],
                before=before, after=current if comparable else None,
                comparable=int(comparable),
                unchanged=int(current == before) if comparable else None,
            )
