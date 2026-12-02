from pyrevit import revit, DB

doc = revit.doc
uidoc = revit.uidoc


def get_host_element(element):
    """Get the host element of a FamilyInstance."""

    if not isinstance(element, DB.FamilyInstance):
        return None

    # Method 1: Get Host directly
    host = element.Host

    if host:
        return host

    # Method 2: Get Host from HostFace
    host_face = element.HostFace

    if host_face:
        host = doc.GetElement(host_face.ElementId)

        if host:
            return host

    return None


# Get selected elements
selected_ids = uidoc.Selection.GetElementIds()

for element_id in selected_ids:

    element = doc.GetElement(element_id)

    host = get_host_element(element)

    if host:
        print("Family: {}".format(element.Name))
        print("Family ID: {}".format(element.Id))
        print("Host: {}".format(host.Name))
        print("Host ID: {}".format(host.Id))
        print("Host Category: {}".format(
            host.Category.Name if host.Category else "None"
        ))

    else:
        print("{} - No Host".format(element.Name))