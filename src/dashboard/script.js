async function uploadImage() {

    const input = document.getElementById("imageInput");
    const button = document.getElementById("uploadButton");
    const status = document.getElementById("status");

    const file = input.files[0];

    if (!file) {
        status.textContent = "Please select an image.";
        return;
    }

    const formData = new FormData();
    formData.append("image", file);

    button.disabled = true;
    status.textContent = "Uploading and processing...";

    document.getElementById("resultPanel").classList.add("hidden");

    try {

        const response = await fetch("/upload", {
            method: "POST",
            body: formData
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Upload failed");
        }

        document.getElementById("uploadedImage").src = data.image;

        document.getElementById("result").textContent =
            JSON.stringify(data.result, null, 2);

        document.getElementById("resultPanel").classList.remove("hidden");

        status.textContent = "Processing complete!";

    } catch (error) {

        status.textContent = "Error: " + error.message;

    } finally {

        button.disabled = false;

    }
}