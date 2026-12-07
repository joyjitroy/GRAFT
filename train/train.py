import sys, json, time, numpy as np, torch, torch.nn as nn, torchvision
from torch.utils.data import DataLoader, TensorDataset
from torchvision import transforms as T, models
torch.manual_seed(0); np.random.seed(0)
S = 64; NTRAIN = 5000; NVAL = 1000; EPOCHS = 3
def load(ds):
    root = "data"
    if ds == "cifar10":
        tr = torchvision.datasets.CIFAR10(root, train=True, download=True)
        X = np.array(tr.data); y = np.array(tr.targets); names = tr.classes
    elif ds == "pathmnist":
        import medmnist
        d = medmnist.PathMNIST(split="train", download=True, root=root, size=28)
        X = d.imgs; y = d.labels.flatten(); names = [f"c{i}" for i in range(9)]
    elif ds == "gtsrb":
        tr = torchvision.datasets.GTSRB(root, split="train", download=True)
        idx = np.random.permutation(len(tr))[:NTRAIN+NVAL]
        X = np.stack([np.array(tr[i][0].convert("RGB").resize((S, S))) for i in idx])
        y = np.array([tr[i][1] for i in idx]); names = [f"s{i}" for i in range(43)]
        return X, y, names
    idx = np.random.permutation(len(X))[:NTRAIN+NVAL]
    return X[idx], y[idx], names
def prep(X):
    t = torch.from_numpy(X).permute(0,3,1,2).float()/255.
    t = nn.functional.interpolate(t, size=(S,S), mode="bilinear", align_corners=False)
    m = torch.tensor([0.485,0.456,0.406]).view(1,3,1,1); s = torch.tensor([0.229,0.224,0.225]).view(1,3,1,1)
    return (t-m)/s
def build(arch, n):
    if arch == "resnet18":
        m = models.resnet18(weights=models.ResNet18_Weights.IMAGENET1K_V1); m.fc = nn.Linear(512, n)
    else:
        m = models.mobilenet_v3_small(weights=models.MobileNet_V3_Small_Weights.IMAGENET1K_V1)
        m.classifier[3] = nn.Linear(m.classifier[3].in_features, n)
    return m
def run(ds, arch):
    X, y, names = load(ds); n = len(names)
    Xt, yt = prep(X[:NTRAIN]), torch.from_numpy(y[:NTRAIN]).long()
    Xv, yv = prep(X[NTRAIN:]), torch.from_numpy(y[NTRAIN:]).long()
    m = build(arch, n); opt = torch.optim.Adam(m.parameters(), 1e-3); lf = nn.CrossEntropyLoss()
    dl = DataLoader(TensorDataset(Xt, yt), batch_size=64, shuffle=True)
    t0 = time.time()
    for ep in range(EPOCHS):
        m.train()
        for xb, yb in dl:
            opt.zero_grad(); lf(m(xb), yb).backward(); opt.step()
    m.eval()
    with torch.no_grad(): acc = (m(Xv).argmax(1) == yv).float().mean().item()
    name = f"{ds}_{arch}"
    torch.onnx.export(m, torch.randn(1,3,S,S), f"models/{name}.onnx", input_names=["x"], output_names=["logits"], opset_version=17, dynamo=False)
    meta = dict(name=name, dataset=ds, arch=arch, size=S, n_classes=n, val_acc=round(acc,4), train_s=round(time.time()-t0,1), epochs=EPOCHS, ntrain=NTRAIN, nval=NVAL)
    json.dump(meta, open(f"models/{name}.json","w")); np.savez_compressed(f"models/{name}_val.npz", x=Xv[:200].numpy().astype(np.float32), y=yv[:200].numpy())
    print(meta, flush=True)
if __name__ == "__main__":
    for ds in ["cifar10","pathmnist","gtsrb"]:
        for arch in ["mobilenetv3","resnet18"]:
            run(ds, arch)
