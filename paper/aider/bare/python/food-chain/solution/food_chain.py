def recite(start_verse, end_verse):
    animals = [
        "fly",
        "spider",
        "bird",
        "cat",
        "dog",
        "goat",
        "cow",
        "horse"
    ]
    
    reactions = {
        "fly": None,
        "spider": "It wriggled and jiggled and tickled inside her.",
        "bird": "How absurd to swallow a bird!",
        "cat": "Imagine that, to swallow a cat!",
        "dog": "What a hog, to swallow a dog!",
        "goat": "Just opened her throat and swallowed a goat!",
        "cow": "I don't know how she swallowed a cow!",
        "horse": "She's dead, of course!"
    }
    
    result = []
    
    for i in range(start_verse - 1, end_verse):
        if i > start_verse - 1:
            result.append("")
            
        animal = animals[i]
        result.append(f"I know an old lady who swallowed a {animal}.")
        
        if animal == "horse":
            result.append(reactions["horse"])
        else:
            if reactions[animal]:
                result.append(reactions[animal])
            
            # Add cumulative lines
            for j in range(i, 0, -1):
                current_animal = animals[j]
                prev_animal = animals[j-1]
                
                if prev_animal == "spider":
                    result.append(f"She swallowed the {current_animal} to catch the {prev_animal} that wriggled and jiggled and tickled inside her.")
                else:
                    result.append(f"She swallowed the {current_animal} to catch the {prev_animal}.")
            
            result.append("I don't know why she swallowed the fly. Perhaps she'll die.")
            
    return result
