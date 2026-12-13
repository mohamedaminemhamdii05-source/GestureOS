import os
import subprocess
import time

def show_all_diagrams():
    """Open all .puml files in VS Code tabs"""
    diagrams_dir = "docs/diagrams"
    
    # Get all .puml files
    puml_files = [f for f in os.listdir(diagrams_dir) if f.endswith(".puml")]
    
    if not puml_files:
        print("❌ No .puml files found!")
        return
    
    print(f"📁 Found {len(puml_files)} diagram(s):")
    for f in puml_files:
        print(f"   - {f}")
    
    # Open each file in VS Code
    for puml_file in puml_files:
        file_path = os.path.join(diagrams_dir, puml_file)
        subprocess.run(["code", file_path])
        time.sleep(0.5)  # Small delay to prevent UI overload
    
    print("\n✅ All diagrams opened in VS Code tabs!")
    print("💡 Press Alt+D on each tab to preview the diagram")

def preview_all_at_once():
    """Generate preview images and open them"""
    diagrams_dir = "docs/diagrams"
    output_dir = "docs/previews"
    os.makedirs(output_dir, exist_ok=True)
    
    puml_files = [f for f in os.listdir(diagrams_dir) if f.endswith(".puml")]
    
    print("🔄 Generating previews...")
    
    for puml_file in puml_files:
        input_path = os.path.join(diagrams_dir, puml_file)
        output_path = os.path.join(output_dir, puml_file.replace(".puml", ".png"))
        
        # Generate PNG using PlantUML jar
        subprocess.run([
            "java", "-jar", "plantuml.jar",
            input_path,
            "-tpng",
            "-o", os.path.abspath(output_dir)
        ], capture_output=True)
        
        # Open the generated image
        os.startfile(output_path)  # Windows
        # For Mac: subprocess.run(["open", output_path])
        # For Linux: subprocess.run(["xdg-open", output_path])
        time.sleep(0.5)
    
    print("✅ All previews opened!")

if __name__ == "__main__":
    print("=" * 50)
    print("  🖐️   PLANTUML DIAGRAM VIEWER")
    print("=" * 50)
    print("\nChoose an option:")
    print("1. Open all .puml files in VS Code tabs")
    print("2. Generate and open image previews")
    
    choice = input("\nEnter choice (1 or 2): ").strip()
    
    if choice == "1":
        show_all_diagrams()
    elif choice == "2":
        preview_all_at_once()
    else:
        print("❌ Invalid choice")