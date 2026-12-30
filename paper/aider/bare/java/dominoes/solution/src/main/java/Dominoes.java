import java.util.List;

class Dominoes {

    List<Domino> formChain(List<Domino> inputDominoes) throws ChainNotFoundException {
        if (inputDominoes.isEmpty()) {
            return List.of();
        }

        int n = inputDominoes.size();
        boolean[] used = new boolean[n];
        List<Domino> chain = new java.util.ArrayList<>();

        // Try starting with the first domino in its original orientation
        used[0] = true;
        chain.add(inputDominoes.get(0));
        
        if (solve(inputDominoes, used, chain)) {
            return chain;
        }
        
        // Backtrack
        chain.remove(chain.size() - 1);
        used[0] = false;

        // Try starting with the first domino flipped
        Domino flipped = new Domino(inputDominoes.get(0).getRight(), inputDominoes.get(0).getLeft());
        used[0] = true;
        chain.add(flipped);
        
        if (solve(inputDominoes, used, chain)) {
            return chain;
        }
        
        throw new ChainNotFoundException("No domino chain found.");
    }
    
    private boolean solve(List<Domino> inputDominoes, boolean[] used, List<Domino> chain) {
        if (chain.size() == inputDominoes.size()) {
            // Check if the chain is closed
            Domino first = chain.get(0);
            Domino last = chain.get(chain.size() - 1);
            return first.getLeft() == last.getRight();
        }
        
        int lastVal = chain.get(chain.size() - 1).getRight();
        
        for (int i = 0; i < inputDominoes.size(); i++) {
            if (!used[i]) {
                Domino d = inputDominoes.get(i);
                
                // Try matching left side
                if (d.getLeft() == lastVal) {
                    used[i] = true;
                    chain.add(d);
                    if (solve(inputDominoes, used, chain)) {
                        return true;
                    }
                    chain.remove(chain.size() - 1);
                    used[i] = false;
                }
                
                // Try matching right side (if different from left)
                if (d.getRight() == lastVal && d.getLeft() != d.getRight()) {
                    used[i] = true;
                    Domino flipped = new Domino(d.getRight(), d.getLeft());
                    chain.add(flipped);
                    if (solve(inputDominoes, used, chain)) {
                        return true;
                    }
                    chain.remove(chain.size() - 1);
                    used[i] = false;
                }
            }
        }
        
        return false;
    }
}
