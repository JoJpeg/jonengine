import bpy

# --------------------------------------------------------------------
# GLOBAL STATE
# --------------------------------------------------------------------
INPUT_STATE = {
    'mouse': {'x': 0.0, 'y': 0.0, 'viewport_x': 0.0, 'viewport_y': 0.0, 'delta_x': 0.0, 'delta_y': 0.0},
    'keys': {}
}


RUNNING = False  # whether operator is active

# --------------------------------------------------------------------
# CODE FROM read_geo_setups.py (integrated for single-file usage)
# --------------------------------------------------------------------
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

def scan_geo_nodes_python_inputs(obj):
    """
    Scans the active object's Geometry Nodes modifier for Group Input and PythonInput nodes.
    Returns a list of node info dicts (as in read_geo_setups.py).
    """
    gn_mod = next((m for m in obj.modifiers if m.type == 'NODES' and m.node_group), None)
    if gn_mod is None:
        print(f"[DEBUG] scan_geo_nodes_python_inputs: Selected object '{obj.name}' has no Geometry Nodes modifier.")
        return []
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

    return output


# --------------------------------------------------------------------
# INPUT ACCESS HELPERS
# --------------------------------------------------------------------
def get_mouse_axis(axis_name):
    if axis_name.lower() in ('raw_x',):
        return INPUT_STATE['mouse']['x']
    elif axis_name.lower() in ('raw_y',):
        return INPUT_STATE['mouse']['y']
    elif axis_name.lower() in ('x',):
        return INPUT_STATE['mouse']['viewport_x']
    elif axis_name.lower() in ('y',):
        return INPUT_STATE['mouse']['viewport_y']
    elif axis_name.lower() in ('delta_x',):
        return INPUT_STATE['mouse']['delta_x']
    elif axis_name.lower() in ('delta_y',):
        return INPUT_STATE['mouse']['delta_y']
    return 0.0


def is_key_pressed(key_name):
    pressed = INPUT_STATE['keys'].get(key_name.upper(), False)
    #print(f"[DEBUG] is_key_pressed: key_name={key_name}, pressed={pressed}")
    return pressed


# --------------------------------------------------------------------
# PYTHON INPUT NODE HANDLING
# --------------------------------------------------------------------
def scan_python_inputs(modifier):
    node_tree = modifier.node_group
    python_inputs = {}
    #print(f"[DEBUG] scan_python_inputs: Scanning nodes in {modifier}")
    #print(f"[DEBUG] scan_python_inputs: Found {len(node_tree.nodes)} total nodes")
    for node in node_tree.nodes:
        #print(f"[DEBUG] scan_python_inputs: Node '{node.name}' type='{node.type}'")
        if node.type == 'GROUP' and node.node_tree:
            #print(f"[DEBUG] scan_python_inputs: Group node '{node.name}' has node_tree.name='{node_tree.name}'")
            pass
        if node.type == 'GROUP' and node.node_tree and node.node_tree.name.startswith("PythonInput"):
            #print(f"[DEBUG] scan_python_inputs: Found PythonInput node '{node.name}'")
            modifier_inputs = {}
            for inp in node.inputs:
                if inp.is_linked and inp.name not in ['Input Type', 'Input Params']:
                    for link in inp.links:
                        from_socket = link.from_socket
                        if from_socket.node.type == 'GROUP_INPUT':
                            # Find the index of this Group Input output in the Group Input node
                            group_input_outputs = list(from_socket.node.outputs)
                            index = group_input_outputs.index(from_socket)
                            socket_type = get_socket_type(from_socket)
                            socket_value = get_socket_value(from_socket)
                            modifier_inputs[inp.name] = {'index': index, 'type': socket_type, 'default_value': socket_value}
                            #print(f"[DEBUG] scan_python_inputs: Input {inp.name} of {node.name} connected to modifier input {index}")
            if modifier_inputs:
                python_inputs[node.name] = {'node': node, 'modifier_inputs': modifier_inputs}
    #print(f"[DEBUG] scan_python_inputs: python_inputs={list(python_inputs.keys())}")
    return python_inputs


def update_python_inputs(python_inputs_info, modifier):
    for node_name, info in python_inputs_info.items():
        node = info['node']
        input_type = node.inputs['Input Type'].default_value
        string_val = node.inputs['Input Params'].default_value

        #print(f"[DEBUG] update_python_inputs: node={node_name}, input_type={input_type}, string_val={string_val}")

        # Value will be computed per socket below

        #print(f"[DEBUG] update_python_inputs: node={node_name}, value={value}")

        for inp_name, socket_info in info['modifier_inputs'].items():
            index = socket_info['index']
            default_value = socket_info['default_value']
            socket_key = f"Socket_{index}"

            # Compute value based on input_type and string_val
            if input_type == "Mouse":
                if string_val in ['xy', 'delta_xy', 'raw_xy']:
                    if string_val == 'xy':
                        value = (get_mouse_axis('x'), get_mouse_axis('y'), 0)
                    elif string_val == 'raw_xy':
                        value = (get_mouse_axis('raw_x'), get_mouse_axis('raw_y'), 0)
                    elif string_val == 'delta_xy':
                        value = (get_mouse_axis('delta_x'), get_mouse_axis('delta_y'),0)
                    # If default_value is longer, pad with 0.0
                    if isinstance(default_value, (list, tuple)) and len(default_value) > len(value):
                        value = value + (0.0,) * (len(default_value) - len(value))
                elif isinstance(default_value, (list, tuple)) and len(default_value) >= 2:
                    # Assume vector, set (delta_x, delta_y, 0) or similar
                    value = (get_mouse_axis('x'), get_mouse_axis('y'), 0.0)[:len(default_value)]
                else:
                    value = get_mouse_axis(string_val)
            elif input_type == "Key":
                if isinstance(default_value, (list, tuple)):
                    value = [1.0 if is_key_pressed(string_val) else 0.0] * len(default_value)
                else:
                    value = 1.0 if is_key_pressed(string_val) else 0.0
            else:
                if isinstance(default_value, (list, tuple)):
                    value = [0.0] * len(default_value)
                else:
                    value = 0.0

            #print(f"[DEBUG] update_python_inputs: Setting modifier input {socket_key} to {value} (type: {type(value)})")
            modifier[socket_key] = value


# --------------------------------------------------------------------
# MODAL OPERATOR
# --------------------------------------------------------------------
class ExclusiveInteractivePlayback(bpy.types.Operator):
    """Capture all input and forward to PythonInput nodes"""
    bl_idname = "wm.exclusive_playback"
    bl_label = "Exclusive Interactive Playback"

    last_mouse_x = bpy.props.IntProperty(default=0)
    last_mouse_y = bpy.props.IntProperty(default=0)
    python_inputs_info = None
    original_values = None

    def modal(self, context, event):
        global RUNNING
        #print(f"[DEBUG] modal: event.type={event.type}, event.value={event.value}, mouse=({event.mouse_x},{event.mouse_y})")
        obj = context.object
        # ESC stops playback and exits
        if event.type == 'ESC':
            #print("[DEBUG] modal: ESC pressed, cancelling animation and exiting modal.")
            # Restore original modifier input values
            if self.original_values:
                for socket_key, original_value in self.original_values.items():
                    obj.modifiers["GeometryNodes"][socket_key] = original_value
                # Force one final update
                obj.update_tag()
                bpy.context.view_layer.update()
            bpy.ops.screen.animation_cancel(restore_frame=False)
            RUNNING = False
            return {'CANCELLED'}

        # Block *all* other input from reaching Blender
        if event.value in {'PRESS', 'RELEASE'} or event.type.startswith('MOUSE'):
            #print(f"[DEBUG] modal: Swallowing input {event.type} {event.value}")
            pass  # swallow input, no return {'PASS_THROUGH'}

        # Update key states
        if event.value == 'PRESS':
            INPUT_STATE['keys'][event.type] = True
        elif event.value == 'RELEASE':
            INPUT_STATE['keys'][event.type] = False

        # Update mouse deltas only on mouse events
        if event.type in ['MOUSEMOVE', 'INBETWEEN_MOUSEMOVE']:
            INPUT_STATE['mouse']['x'] = float(event.mouse_x)
            INPUT_STATE['mouse']['y'] = float(event.mouse_y)
            # Calculate viewport-relative coordinates
            region = context.region
            if region:
                INPUT_STATE['mouse']['viewport_x'] = float(event.mouse_x - region.x)
                INPUT_STATE['mouse']['viewport_y'] = float(event.mouse_y - region.y)
            else:
                INPUT_STATE['mouse']['viewport_x'] = float(event.mouse_x)
                INPUT_STATE['mouse']['viewport_y'] = float(event.mouse_y)
            INPUT_STATE['mouse']['delta_x'] = float(event.mouse_x - self.last_mouse_x)
            INPUT_STATE['mouse']['delta_y'] = float(event.mouse_y - self.last_mouse_y)
            self.last_mouse_x = event.mouse_x
            self.last_mouse_y = event.mouse_y

        # Update PythonInput nodes
        if self.python_inputs_info:
            update_python_inputs(self.python_inputs_info, obj.modifiers["GeometryNodes"])
            # Force geometry update after changing modifier inputs
            obj.update_tag()
            bpy.context.view_layer.update()

        return {'RUNNING_MODAL'}

    def invoke(self, context, event):
        global RUNNING
        #print("[DEBUG] invoke: Operator invoked.")
        if RUNNING:
            #print("[DEBUG] invoke: Already running.")
            self.report({'INFO'}, "Already running")
            return {'CANCELLED'}

        obj = context.object
        if not obj or "GeometryNodes" not in obj.modifiers:
            #print("[DEBUG] invoke: No active object or no GeometryNodes modifier.")
            self.report({'ERROR'}, "Active object has no GeometryNodes modifier")
            return {'CANCELLED'}

        self.python_inputs_info = scan_python_inputs(obj.modifiers["GeometryNodes"])

        # Print found PythonInput nodes
        if self.python_inputs_info:
            print(f"Found PythonInput nodes: {list(self.python_inputs_info.keys())}")
        else:
            print("No PythonInput nodes found.")
        self.original_values = {}
        for node_name, info in self.python_inputs_info.items():
            for inp_name, socket_info in info['modifier_inputs'].items():
                index = socket_info['index']
                socket_key = f"Socket_{index}"
                self.original_values[socket_key] = socket_info['default_value']

        self.last_mouse_x = event.mouse_x
        self.last_mouse_y = event.mouse_y
        region = context.region
        INPUT_STATE['mouse']['x'] = float(event.mouse_x)
        INPUT_STATE['mouse']['y'] = float(event.mouse_y)
        if region:
            INPUT_STATE['mouse']['viewport_x'] = float(event.mouse_x - region.x)
            INPUT_STATE['mouse']['viewport_y'] = float(event.mouse_y - region.y)
        else:
            INPUT_STATE['mouse']['viewport_x'] = float(event.mouse_x)
            INPUT_STATE['mouse']['viewport_y'] = float(event.mouse_y)
        INPUT_STATE['mouse']['delta_x'] = 0.0
        INPUT_STATE['mouse']['delta_y'] = 0.0
        INPUT_STATE['keys'].clear()

        RUNNING = True
        #print("[DEBUG] invoke: Starting modal handler and animation play.")
        context.window_manager.modal_handler_add(self)

        bpy.ops.screen.animation_play()
        return {'RUNNING_MODAL'}


# --------------------------------------------------------------------
# REGISTER
# --------------------------------------------------------------------
def register():
    bpy.utils.register_class(ExclusiveInteractivePlayback)

def unregister():
    bpy.utils.unregister_class(ExclusiveInteractivePlayback)

if __name__ == "__main__":
    register()
