import saiko_engine

def main():
    print("--- Booting SAIKO Framework ---")
    
    # THE MOMENT OF TRUTH: Calling the Native C function from Python
    print("Passing data from Python -> C Engine...\n")
    
    saiko_engine.print_message("HELLO SAIKO! This text is being processed by the C Engine!")

if __name__ == "__main__":
    main()