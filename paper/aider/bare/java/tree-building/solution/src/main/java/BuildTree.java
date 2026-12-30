import java.util.ArrayList;
import java.util.HashMap;
import java.util.Map;
import java.util.Collections;

class BuildTree {

    TreeNode buildTree(ArrayList<Record> records) throws InvalidRecordsException {
        if (records.isEmpty()) {
            return null;
        }

        int size = records.size();
        Map<Integer, TreeNode> nodeMap = new HashMap<>();
        
        // Validate records and create nodes
        for (Record record : records) {
            int id = record.getRecordId();
            int parentId = record.getParentId();

            // Check if ID is within valid range [0, size)
            if (id < 0 || id >= size) {
                throw new InvalidRecordsException("Invalid Records");
            }

            // Check parent ID constraints
            if (id == 0) {
                if (parentId != 0) {
                    throw new InvalidRecordsException("Invalid Records");
                }
            } else {
                if (parentId >= id) {
                    throw new InvalidRecordsException("Invalid Records");
                }
            }

            // Check for duplicate IDs
            if (nodeMap.containsKey(id)) {
                throw new InvalidRecordsException("Invalid Records");
            }

            nodeMap.put(id, new TreeNode(id));
        }

        // Check if all IDs from 0 to size-1 are present
        for (int i = 0; i < size; i++) {
            if (!nodeMap.containsKey(i)) {
                throw new InvalidRecordsException("Invalid Records");
            }
        }

        // Build the tree structure
        for (Record record : records) {
            int id = record.getRecordId();
            int parentId = record.getParentId();
            
            TreeNode childNode = nodeMap.get(id);
            TreeNode parentNode = nodeMap.get(parentId);

            if (parentId != id) {
                parentNode.getChildren().add(childNode);
            }
        }

        // Sort children for each node to ensure deterministic order
        for (TreeNode node : nodeMap.values()) {
            Collections.sort(node.getChildren());
        }

        return nodeMap.get(0);
    }

}
