import bpy
import json
import mathutils

def make_json_serializable(val):
    if isinstance(val, (mathutils.Vector, mathutils.Color, mathutils.Euler)):
        return list(val)
    elif isinstance(val, mathutils.Matrix):
        return [list(row) for row in val]
    elif hasattr(val, "__iter__") and not isinstance(val, (str, bytes)):
        return [make_json_serializable(v) for v in val]
    return val

def get_socket_type(socket):
    return getattr(socket, "bl_socket_idname", type(socket).__name__)

def get_socket_value(socket):
    if hasattr(socket, "default_value"):
        return make_json_serializable(socket.default_value)
    return None

obj = bpy.context.object

if obj is None:
    print("No active object selected.")
else:
    gn_mod = next((m for m in obj.modifiers if m.type == 'NODES' and m.node_group), None)
    if gn_mod is None:
        print(f"Selected object '{obj.name}' has no Geometry Nodes modifier.")
    else:
        node_tree = gn_mod.node_group
        output = []

        # Build a lookup of links: (to_node, to_socket) -> (from_node, from_socket)
        links_to_map = {}
        links_from_map = {}
        for link in node_tree.links:
            key_to = (link.to_node.name, link.to_socket.name)
            links_to_map.setdefault((link.from_node.name, link.from_socket.name), []).append(
                (link.to_node.name, link.to_socket.name)
            )
            links_from_map[key_to] = {
                "from_node": link.from_node.name,
                "from_socket": link.from_socket.name
            }

        # Filter nodes: Group Input + PythonInput nodes
        for node in node_tree.nodes:
            if node.type == 'GROUP_INPUT' or (node.type == 'GROUP' and "PythonInput" in node.node_tree.name):
                node_info = {
                    "node_name": node.name,
                    "node_type": node.type,
                    "inputs": [],
                    "outputs": []
                }

                # Inputs
                for inp in node.inputs:
                    linked_from = links_from_map.get((node.name, inp.name))
                    node_info["inputs"].append({
                        "name": inp.name,
                        "type": get_socket_type(inp),
                        "is_linked": inp.is_linked,
                        "linked_from": linked_from,
                        "value": get_socket_value(inp)
                    })

                # Outputs
                for outp in node.outputs:
                    linked_to_list = links_to_map.get((node.name, outp.name))
                    if linked_to_list:
                        # Format as NodeName['SocketName']
                        linked_to_formatted = [f"{n}['{s}']" for n, s in linked_to_list]
                        # Join multiple links with comma if needed
                        linked_to_str = ", ".join(linked_to_formatted)
                    else:
                        linked_to_str = None
                    node_info["outputs"].append({
                        "name": outp.name,
                        "type": get_socket_type(outp),
                        "is_linked": outp.is_linked,
                        "link": linked_to_str
                    })

                output.append(node_info)

        # Print JSON
        json_text = json.dumps(output, indent=4)
        for line in json_text.splitlines():
            print(line)
