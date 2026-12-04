def make_figure():
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots()
        ax.plot([1,2,3],[1,4,9])
        return fig
    except Exception:
        return None
